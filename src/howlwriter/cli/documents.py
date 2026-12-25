"""The documents that the reading commands (`lint`, `evaluate`) were asked about.

Paths stay as they were typed, so a report names a document the way its owner did.
"""

from __future__ import annotations

import os
import sys
from typing import Callable


def is_one_file(arguments: list[str], expand: Callable[[str], str] = str) -> bool:
    """One argument that is no folder: the command answers for that document alone."""
    return len(arguments) == 1 and not os.path.isdir(expand(arguments[0]))


def find_documents(
    arguments: list[str], suffixes: tuple[str, ...], expand: Callable[[str], str] = str
) -> list[tuple[str, Exception | None]]:
    """Each named file, and each folder's documents with one of these suffixes.

    With each path comes the reason it cannot be read, if that is already known:
    an empty folder, or one that cannot be listed. A file that is reached twice is
    listed once.
    """
    found: dict[str, tuple[str, Exception | None]] = {}
    for argument in arguments:
        documents: list[tuple[str, Exception | None]] = [(argument, None)]
        if os.path.isdir(expand(argument)):
            documents = _in_folder(argument, suffixes, expand) or [
                (argument, ValueError("no documents in this folder"))]
        for document, problem in documents:
            found.setdefault(os.path.realpath(expand(document)), (document, problem))
    return list(found.values())


def _in_folder(
    folder: str, suffixes: tuple[str, ...], expand: Callable[[str], str]
) -> list[tuple[str, Exception | None]]:
    top = expand(folder)
    documents: list[tuple[str, Exception | None]] = []
    unlisted: list[OSError] = []

    def shown(path: str) -> str:
        return folder if path == top else os.path.join(folder, os.path.relpath(path, top))

    # os.walk does not follow links to folders.
    for root, folders, files in os.walk(top, onerror=unlisted.append):
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        for name in sorted(files):
            path = os.path.join(root, name)
            if name.startswith(".") or not name.lower().endswith(suffixes):
                continue
            if os.path.isfile(path) or not os.path.exists(path):  # no pipes or devices
                documents.append((shown(path), None))
    return documents + [(shown(error.filename), error) for error in unlisted]


def printable(path: str) -> str:
    r"""A path for text output: bytes that are no valid text appear as \xNN."""
    return os.fsencode(path).decode("utf-8", "backslashreplace")


def unreadable(document: str, error: Exception) -> dict[str, str]:
    """Name a document that could not be read on stderr, and return its report entry."""
    reason = (error.strerror if isinstance(error, OSError) else None) or str(error)
    reason = reason.removeprefix(f"could not read {document}: ")
    print(f"error: {printable(document)}: {printable(reason)}", file=sys.stderr)
    return {"path": document, "error": reason}
