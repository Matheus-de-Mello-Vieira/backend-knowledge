"""Resolve and encode Markdown note paths using this Obsidian vault's link style."""

from __future__ import annotations

import urllib.parse
from collections import defaultdict
from pathlib import Path
import re


LINK_START_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(")


def vault_root_for(root: Path, explicit: Path | None) -> Path:
    """A single-file run needs the vault root; its parent is not enough."""
    if explicit is None and root.is_file():
        raise ValueError("pass --vault-root when processing a single Markdown file")
    vault_root = (explicit or root).resolve()
    if not vault_root.is_dir():
        raise ValueError(f"vault root is not a directory: {vault_root}")
    if not root.resolve().is_relative_to(vault_root):
        raise ValueError(f"target is outside vault root: {root}")
    return vault_root


def markdown_files(root: Path) -> list[Path]:
    """Read vault notes, not hidden tool caches and metadata directories."""
    if root.is_file():
        return [root]
    return sorted(
        path for path in root.rglob("*.md")
        if not any(part.startswith(".") for part in path.relative_to(root).parts)
    )


def markdown_links(text: str):
    """Yield inline links, including destinations with balanced parentheses."""
    cursor = 0
    while match := LINK_START_RE.search(text, cursor):
        depth = 1
        position = match.end()
        while position < len(text) and depth:
            char = text[position]
            if char == "\\":
                position += 2
                continue
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            position += 1
        if depth == 0:
            yield match.start(), position, match.group(1), text[match.end():position - 1]
            cursor = position
        else:
            cursor = match.end()


def encode_path(path: str) -> str:
    # Obsidian recognized %20 in the vault but treated %2C as literal filename text.
    return urllib.parse.quote(path, safe="/,.-_")


def vault_destination(target: Path, vault_root: Path) -> str:
    return encode_path(target.resolve().relative_to(vault_root).as_posix())


class LinkResolver:
    """Resolve old Markdown links without guessing among duplicate note names."""

    def __init__(self, vault_root: Path) -> None:
        self.vault_root = vault_root
        by_name: dict[str, list[Path]] = defaultdict(list)
        for path in markdown_files(vault_root):
            by_name[path.name.casefold()].append(path.resolve())
        self.by_name = by_name

    def resolve(self, source: Path, path_part: str) -> Path:
        decoded = urllib.parse.unquote(path_part)
        source_relative = (source.parent / decoded).resolve()
        vault_relative = (self.vault_root / decoded.lstrip("/")).resolve()
        if decoded.startswith(("../", "./")):
            candidates = (source_relative,)
        elif "/" in decoded:
            candidates = (vault_relative, source_relative)
        else:
            candidates = (source_relative, vault_relative)
        for candidate in candidates:
            if candidate.is_file() and candidate.is_relative_to(self.vault_root):
                return candidate

        # Obsidian also resolves a unique basename without its folder. This
        # recovers stale moved-note links, but never selects an ambiguous name.
        matches = self.by_name.get(Path(decoded).name.casefold(), [])
        if len(matches) == 1:
            return matches[0]
        return candidates[0]
