"""Layered config loading: defaults -> mode -> user profile -> project -> request.

Each layer is a partial mapping; only the keys a layer actually sets are
applied, field by field, on top of the previous layer's full config. A
project config that only sets banned_words does not clobber a mode's
citation_style -- that per-field merge is the entire point of the layering
model in the spec.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Any

from howlwriter.config.defaults import default_config
from howlwriter.config.schema import WITHOUT_EFFECT, BannedWord, HowlWriterConfig
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.reading import load_mapping, read_instructions
from howlwriter.linting.rules import PATTERN_KEY_TO_RULE_CODE

_log = logging.getLogger(__name__)

MODE_OVERRIDES: dict[WritingMode, dict[str, Any]] = {
    WritingMode.CASUAL: {"humanization_strength": "high", "editing_strength": "low"},
    WritingMode.PROFESSIONAL: {"humanization_strength": "medium", "editing_strength": "medium"},
    WritingMode.LINKEDIN: {
        "humanization_strength": "high",
        "editing_strength": "low",
        "research_depth": "none",
    },
    WritingMode.TECHNICAL: {"humanization_strength": "low", "fact_checking_strength": "high"},
    WritingMode.DOCUMENTATION: {"humanization_strength": "low", "editing_strength": "medium"},
    WritingMode.ACADEMIC: {
        "fact_checking_strength": "high",
        "research_depth": "deep",
        "citation_style": "apa7",
        "editing_strength": "high",
    },
    WritingMode.EMAIL: {"humanization_strength": "medium", "editing_strength": "low"},
    WritingMode.ARTICLE: {"humanization_strength": "medium", "fact_checking_strength": "medium"},
    WritingMode.CUSTOM: {},
}


@dataclass
class _Layer(HowlWriterConfig):
    """What a layer can say. A banned word needs no replacement."""

    banned_words: list[str | BannedWord] = field(default_factory=list)


def apply_overrides(
    config: HowlWriterConfig, overrides: dict[str, Any], what: str = "config"
) -> HowlWriterConfig:
    """Returns a new config with only the keys present in `overrides` replaced."""
    changed = deepcopy(config)
    for name, value in read_instructions(overrides, _Layer, what).items():
        if name == "banned_words":
            value = [BannedWord(word) if isinstance(word, str) else BannedWord(**word) for word in value]
        setattr(changed, name, value)
    return changed


def _apply_file(config: HowlWriterConfig, path: str | Path) -> HowlWriterConfig:
    """`config` with what a file says. A rule in it that nothing keeps is named."""
    said = load_mapping(Path(path), str(path), may_be_empty=True)
    config = apply_overrides(config, said, str(path))
    if unused := [name for name in WITHOUT_EFFECT if name in said]:
        _log.warning("Without effect in %s, because nothing uses it yet: %s", path, ", ".join(unused))
    if unknown := [name for name in config.banned_patterns if name not in PATTERN_KEY_TO_RULE_CODE]:
        _log.warning("No check looks for these banned_patterns of %s: %s. The checks are %s.",
                     path, ", ".join(unknown), ", ".join(PATTERN_KEY_TO_RULE_CODE))
    return config


class ConfigLoader:
    """Runs the full defaults -> mode -> user -> project -> request pipeline."""

    def load(
        self,
        *,
        mode: WritingMode | None = None,
        user_profile_path: str | Path | None = None,
        project_config_path: str | Path | None = None,
        request_overrides: dict[str, Any] | None = None,
    ) -> HowlWriterConfig:
        config = default_config()

        if mode is not None:
            config = apply_overrides(config, MODE_OVERRIDES.get(mode, {}))

        if user_profile_path is not None:
            config = _apply_file(config, user_profile_path)

        if project_config_path is not None:
            config = _apply_file(config, project_config_path)

        if request_overrides:
            config = apply_overrides(config, request_overrides)

        return config
