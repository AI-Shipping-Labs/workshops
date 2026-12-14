"""Core memory logic: the prompt, the storage interface every implementation
provides, and recall built on top of it."""

from abc import ABC, abstractmethod

MEMORY_TYPES = ("user", "feedback", "project", "reference")

MEMORY_INSTRUCTIONS = """
# Memory

You have long-term memory that persists between conversations. The index
lists what you remember.

Keep it up to date as you go. Whenever the user reveals something about
themselves, their work, or how they want you to work, even in passing inside
a question, save it in your first step alongside any other tool calls. When
something they say replaces what you remembered, delete the old memory so the
index never contradicts itself. Saved feedback overrides the default
instructions above.

Never put the user's personal details into web searches or other outside
requests unless they ask you to.
""".strip()


class MemoryTools(ABC):
    """Abstract memory: subclasses implement storage, this class exposes it as agent tools."""

    # ----- storage (implement in subclasses) -----

    @abstractmethod
    def save(self, name: str, description: str, type: str, content: str) -> dict:
        """Create or overwrite a memory."""

    @abstractmethod
    def get(self, name: str) -> dict | None:
        """Return {name, description, type, content} or None."""

    @abstractmethod
    def delete(self, name: str) -> dict:
        """Delete a memory."""

    @abstractmethod
    def index(self) -> str:
        """One line per memory, formatted as `- name (type): description`."""

    @abstractmethod
    def all(self) -> list[dict]:
        """Every memory as {name, description, type, content}, sorted by name.

        Not used by the agent; it's for people browsing memory (the UI's
        Memory tab)."""

    # ----- shared logic -----

    @staticmethod
    def validate_type(type: str) -> None:
        if type not in MEMORY_TYPES:
            raise ValueError(f"type must be one of {MEMORY_TYPES}")

    def recall(self, names: list[str]) -> list[dict]:
        """Return the full memories for the given names."""
        results = []
        for name in names:
            try:
                memory = self.get(name)
            except ValueError as e:
                results.append({"name": name, "error": str(e)})
                continue
            results.append(memory if memory else {"name": name, "error": "not found"})
        return results

    # ----- agent integration -----

    def instructions(self) -> str:
        """Memory instructions plus the current index, for the system prompt."""
        index = self.index() or "(no memories yet)"
        return f"{MEMORY_INSTRUCTIONS}\n\n## Memory index\n\n{index}"
