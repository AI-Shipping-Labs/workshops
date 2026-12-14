"""File-based memory: one Markdown file per memory plus a MEMORY.md index."""

import re
from pathlib import Path

from .base import MemoryTools

INDEX_FILE = "MEMORY.md"

# Names become file names, so only kebab-case: no "/", "..", or spaces.
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class FileBasedMemoryTools(MemoryTools):
    """A directory of memory files plus a MEMORY.md index."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        if not NAME_RE.match(name):
            raise ValueError(f"invalid memory name {name!r}: use kebab-case, e.g. 'prefers-python'")
        return self.root / f"{name}.md"

    @staticmethod
    def _parse(text: str) -> dict:
        meta, body = {}, text
        if text.startswith("---\n"):
            header, _, body = text[4:].partition("\n---\n")
            for line in header.splitlines():
                key, sep, value = line.strip().partition(":")
                if sep and value.strip():
                    meta[key.strip()] = value.strip()
        meta["content"] = body.strip()
        return meta

    def save(self, name: str, description: str, type: str, content: str) -> dict:
        """Create or overwrite a memory and refresh the index."""
        self.validate_type(type)
        path = self._path(name)
        existed = path.exists()
        description = " ".join(description.split())
        path.write_text(
            "---\n"
            f"name: {name}\n"
            f"description: {description}\n"
            "metadata:\n"
            f"  type: {type}\n"
            "---\n\n"
            f"{content.strip()}\n"
        )
        self._write_index()
        return {"name": name, "status": "updated" if existed else "created"}

    def get(self, name: str) -> dict | None:
        path = self._path(name)
        if not path.exists():
            return None
        return self._parse(path.read_text())

    def delete(self, name: str) -> dict:
        path = self._path(name)
        if not path.exists():
            return {"name": name, "error": "not found"}
        path.unlink()
        self._write_index()
        return {"name": name, "status": "deleted"}

    def all(self) -> list[dict]:
        return [
            self._parse(p.read_text())
            for p in sorted(self.root.glob("*.md"))
            if p.name != INDEX_FILE
        ]

    def _write_index(self) -> None:
        lines = [
            f"- {m.get('name', '?')} ({m.get('type', '?')}): {m.get('description', '')}"
            for m in self.all()
        ]
        (self.root / INDEX_FILE).write_text("\n".join(lines) + ("\n" if lines else ""))

    def index(self) -> str:
        path = self.root / INDEX_FILE
        return path.read_text().strip() if path.exists() else ""
