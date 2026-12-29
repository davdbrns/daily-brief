"""Collects which sources worked during one run."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SourceReport:
    ok: dict[str, dict] = field(default_factory=dict)
    failed: dict[str, dict] = field(default_factory=dict)

    def success(self, source_id: str, name: str, items: int) -> None:
        self.ok[source_id] = {"id": source_id, "name": name, "items": items}

    def failure(self, source_id: str, name: str, error: str) -> None:
        self.failed[source_id] = {"id": source_id, "name": name, "error": error}

    @property
    def checked(self) -> int:
        return len(self.ok) + len(self.failed)

    @property
    def everything_failed(self) -> bool:
        return not self.ok and bool(self.failed)
