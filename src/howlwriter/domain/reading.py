"""Reads files that people write by hand: assignments, outlines, packages, sources, records and settings.

A slip that can only mean one thing is read as it is meant. Everything else is said before the work
starts, because a limit that nobody checks looks like a limit that was kept.
"""

from __future__ import annotations

from collections.abc import Iterator
import dataclasses
from datetime import date
import json
import logging
import math
from pathlib import Path
import re
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import yaml


class _Loader(yaml.SafeLoader):
    """Keeps yes, no, on and off as they stand there: `voice_examples: on` names a setting."""


_BOOL = "tag:yaml.org,2002:bool"
_Loader.yaml_implicit_resolvers = {
    first: [resolver for resolver in resolvers if resolver[0] != _BOOL]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver(_BOOL, re.compile("^(true|True|TRUE|false|False|FALSE)$"), list("tTfF"))

_YES_AND_NO = {"true": True, "yes": True, "on": True, "false": False, "no": False, "off": False}


@dataclasses.dataclass
class Read:
    """What a file says, in the terms of a dataclass, and what was wrong with it."""

    fields: dict[str, Any]
    #: Names that no field has. What stands there is not in `fields`.
    unknown: list[str]
    unusable: list[str]


def _fields(cls: type) -> dict[str, Any]:
    """The fields that a file can have, and their types."""
    hints = get_type_hints(cls)
    return {field.name: hints[field.name] for field in dataclasses.fields(cls) if field.init}


def _groups(hint: Any) -> Iterator[type]:
    """The dataclasses in a type, such as the one in `list[str | Topic] | None`."""
    if dataclasses.is_dataclass(hint):
        yield hint
    for part in get_args(hint):
        yield from _groups(part)


def _places(cls: type, within: str = "", above: tuple[type, ...] = ()) -> Iterator[tuple[str, str]]:
    """Every field that a file for `cls` can have, and its path, such as length_constraints.max_words."""
    for name, hint in _fields(cls).items():
        yield name, within + name
        for part in _groups(hint):
            if part not in (cls, *above):
                yield from _places(part, f"{within}{name}.", (*above, cls))


def _number(value: Any, kind: type) -> Any:
    """The number that is meant, also when it stands there as text. No part of it is dropped."""
    number = float(value)
    if isinstance(value, bool) or not math.isfinite(number) or (kind is int and number % 1):
        raise ValueError
    return kind(number)


def read_fields(data: dict[str, Any], cls: type, *, from_yaml: bool = False) -> Read:
    """Reads what a file says for the dataclass `cls`. An empty field counts as not given."""
    places = list(_places(cls))
    unknown: dict[str, None] = {}
    unusable: list[str] = []

    def group(data: dict[str, Any], kind: type, path: str) -> dict[str, Any]:
        hints, read = _fields(kind), {}
        for name, value in data.items():
            if name not in hints:
                elsewhere = " and ".join(place for known, place in places if known == name)
                unknown[f"unknown field {path}{name}{elsewhere and f' (there is {elsewhere})'}, "
                        f"known are {', '.join(hints)}"] = None
            elif value is not None:
                read[name] = field(value, hints[name], path + name)
        for needed in dataclasses.fields(kind):
            if needed.name not in read and needed.default is needed.default_factory is dataclasses.MISSING:
                unusable.append(f"{path.rstrip('.')} {data!r:.80} has no {needed.name}".strip())
        return read

    def field(value: Any, hint: Any, path: str) -> Any:
        kinds = [part for part in get_args(hint) if part is not NoneType] if (
            get_origin(hint) in (Union, UnionType)) else [hint]
        # Of `str | Topic` the one that has the form of the value.
        kind = next((k for k in kinds if dataclasses.is_dataclass(k) == isinstance(value, dict)), kinds[0])
        base = get_origin(kind) or kind
        if dataclasses.is_dataclass(base):
            if isinstance(value, dict):
                return group(value, base, f"{path}.")
            meant = f"a group of fields such as {next(iter(_fields(base)))}"
        elif base in (list, tuple):
            # One thing without a dash in front of it is a list of one.
            items = value if isinstance(value, list) else [value]
            return [field(item, get_args(kind)[0], path) for item in items if item is not None]
        elif base is str:
            # YAML reads "Compare two plans: a tried and an untried one" as a name with a value.
            if from_yaml and isinstance(value, dict) and len(value) == 1:
                [(name, rest)] = value.items()
                value = f"{name}: {rest}" if isinstance(rest, (str, int, float, date)) else value
            if isinstance(value, (str, int, float, date)) and not isinstance(value, bool):
                return str(value)
            meant = "text"
        elif base is Literal:
            if (word := str(value).lower()) in get_args(kind):
                return word
            meant = " or ".join(get_args(kind))
        elif base is bool:
            if (word := str(value).lower()) in _YES_AND_NO:
                return _YES_AND_NO[word]
            meant = "true or false"
        elif base in (int, float):
            try:
                return _number(value, base)
            except (TypeError, ValueError):
                meant = "a whole number" if base is int else "a number"
        elif base is dict and not isinstance(value, dict):
            meant = "a group of fields"
        elif base is dict and any(_groups(kind)):
            # A group for each name, such as the profiles of a voice.
            of = get_args(kind)[1]
            return {name: field(item or {}, of, f"{path}.{name}") for name, item in value.items()}
        else:
            return value  # Its own reader knows the values, such as the kinds of an outline.
        unusable.append(f"{path}: {value!r:.80} is not {meant}")
        return value

    return Read(group(data, cls, ""), list(unknown), unusable)


def read_instructions(source: str | Path | dict[str, Any], cls: type, what: str) -> dict[str, Any]:
    """What a file wants to be done. A part of it that would not be followed is an error."""
    read = read_fields(load_mapping(source, what), cls, from_yaml=True)
    if problems := read.unknown + read.unusable:
        raise ValueError(f"invalid {what}: {'; '.join(problems)}")
    return read.fields


def say_unknown(entries: dict[str, list[str]]) -> None:
    """Names what was left out of data, once for all entries with it. The rest of them is of use."""
    for problem, names in entries.items():
        logging.getLogger(__name__).warning("Not read in %s: %s", ", ".join(names), problem)


def _repeated(node: yaml.Node | None) -> Iterator[str]:
    """The fields that stand twice in the same group, and where."""
    nodes, seen = [node], set()
    while nodes:
        node = nodes.pop()
        if id(node) in seen:
            continue  # YAML can name a part and use it in several places.
        seen.add(id(node))
        if isinstance(node, yaml.SequenceNode):
            nodes += node.value
        elif isinstance(node, yaml.MappingNode):
            lines: dict[str, int] = {}
            for name, value in node.value:
                nodes.append(value)
                if isinstance(name, yaml.ScalarNode):
                    line = name.start_mark.line + 1
                    if name.value in lines:
                        yield f"{name.value} stands in line {lines[name.value]} and again in line {line}"
                    lines[name.value] = line


def parse(text: str, name: str) -> Any:
    """What a YAML or JSON text says. YAML would read only the last of two fields with the same name."""
    try:
        data = yaml.load(text, _Loader)
        repeated = list(_repeated(yaml.compose(text, _Loader)))
    except yaml.YAMLError as error:
        try:
            return json.loads(text)  # JSON can be indented with tabs, YAML cannot.
        except ValueError:
            raise ValueError(f"{name} is not valid YAML or JSON: {error}") from None
    if repeated:
        raise ValueError(f"{name}: {'; '.join(repeated)}")
    return data


def load_mapping(
    source: str | Path | dict[str, Any], what: str, *, may_be_empty: bool = False
) -> dict[str, Any]:
    """The fields of a YAML or JSON file, of such a text, or of a dict."""
    if isinstance(source, dict):
        return source
    text, file = str(source), None
    if "\n" not in text:
        try:
            file = Path(source) if Path(source).is_file() else None
        except (OSError, ValueError):
            pass  # A text can be too long for the name of a file.
    if file:
        text = file.read_text(encoding="utf-8")
    data = parse(text, str(file or what))
    if data is None and may_be_empty:
        return {}
    if isinstance(data, str) and not file and "\n" not in text:
        raise FileNotFoundError(f"no such file: {source}")
    if not isinstance(data, dict):
        raise ValueError(f"{what} must be a mapping/dict, got {type(data).__name__}")
    return data
