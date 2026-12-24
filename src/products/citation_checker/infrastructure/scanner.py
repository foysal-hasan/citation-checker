"""Compares drafts with their sources in a child process, because hostile text can take very long."""

from __future__ import annotations

from typing import Any

from foundation.infrastructure.limited import LimitedProcess
from products.citation_checker.domain.checks import Material

FUNCTION = "products.citation_checker.domain.checking:scan"


class ChildProcessScanner:
    def __init__(self) -> None:
        self._process = LimitedProcess(seconds=60)

    async def scan(self, material: Material) -> list[dict[str, Any]]:
        return await self._process.run(FUNCTION, {"draft": material.draft, "sources": dict(material.sources)})
