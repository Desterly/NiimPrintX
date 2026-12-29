"""Undo history and the list of recently printed labels."""

import json
import time
from pathlib import Path

from .document import Document, DocumentError


class History:
    """Snapshots of the document, with the label that was being edited."""

    LIMIT = 100
    MERGE_SECONDS = 1.0

    def __init__(self, document: Document, index: int = 0):
        self.reset(document, index)

    def reset(self, document: Document, index: int = 0) -> None:
        self._states = [(document.to_json(), index)]
        self._position = 0
        self._merge_key = None
        self._time = 0.0

    def record(self, document: Document, index: int, merge_key: str | None = None) -> None:
        """Remember a change. Quick changes with the same key, such as typing, become one step."""
        state = (document.to_json(), index)
        if state[0] == self._states[self._position][0]:
            return
        now = time.monotonic()
        merge = merge_key and merge_key == self._merge_key and now - self._time < self.MERGE_SECONDS
        del self._states[self._position + 1 :]
        if merge and self._position > 0:
            self._states[self._position] = state
        else:
            self._states.append(state)
            del self._states[: -self.LIMIT]
            self._position = len(self._states) - 1
        self._merge_key, self._time = merge_key, now

    @property
    def can_undo(self) -> bool:
        return self._position > 0

    @property
    def can_redo(self) -> bool:
        return self._position < len(self._states) - 1

    def undo(self) -> tuple[Document, int]:
        return self._move(-1)

    def redo(self) -> tuple[Document, int]:
        return self._move(1)

    def _move(self, step: int) -> tuple[Document, int]:
        self._position = min(max(self._position + step, 0), len(self._states) - 1)
        self._merge_key = None
        text, index = self._states[self._position]
        return Document.from_json(text), index


class RecentLabels:
    """The labels printed last, newest first. Each is a document with one label."""

    LIMIT = 20

    def __init__(self, path: Path):
        self.path = path
        self.entries: list[Document] = []
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.entries = [Document.from_dict(entry) for entry in stored][: self.LIMIT]
        except (OSError, ValueError, TypeError, DocumentError):
            pass  # A missing or damaged list only costs the shortcuts

    def add(self, entry: Document) -> None:
        self.entries = [entry, *(other for other in self.entries if other != entry)][: self.LIMIT]
        self._save()

    def remove(self, entry: Document) -> None:
        self.entries = [other for other in self.entries if other != entry]
        self._save()

    def _save(self) -> None:
        self.path.write_text(json.dumps([entry.to_dict() for entry in self.entries]), encoding="utf-8")
