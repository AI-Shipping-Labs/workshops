import asyncio
import html
import os
import re
from pathlib import Path

import httpx

from memory import MEMORY_TYPES, FileBasedMemoryTools

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"

WORKDIR = Path(os.getenv("AGENT_WORKDIR", "workspace")).resolve()
BASH_TIMEOUT = int(os.getenv("BASH_TIMEOUT", "60"))
MEMORY = FileBasedMemoryTools(os.getenv("MEMORY_DIR", "memories"))
MAX_OUTPUT = 10_000


async def brave_search(query: str, limit: int = 5):
    """Search the web with the Brave Search API.

    Returns a list of {title, url, description} dicts.
    """
    api_key = os.environ["BRAVE_API_KEY"]
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            BRAVE_URL,
            params={"q": query, "count": min(limit, 20)},
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()

    results = data.get("web", {}).get("results", [])
    return [
        {
            "title": r.get("title"),
            "url": r.get("url"),
            "description": html.unescape(re.sub(r"<[^>]+>", "", r.get("description") or "")),
        }
        for r in results[:limit]
    ]


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    half = MAX_OUTPUT // 2
    return text[:half] + f"\n... [truncated {len(text) - MAX_OUTPUT} chars] ...\n" + text[-half:]


async def bash(command: str):
    """Run a bash command in the agent's working directory.

    Returns {exit_code, stdout, stderr}.
    """
    WORKDIR.mkdir(parents=True, exist_ok=True)
    proc = await asyncio.create_subprocess_exec(
        "bash", "-c", command,
        cwd=WORKDIR,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=BASH_TIMEOUT)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return {"exit_code": None, "stdout": "", "stderr": f"timed out after {BASH_TIMEOUT}s"}

    return {
        "exit_code": proc.returncode,
        "stdout": _truncate(stdout.decode(errors="replace")),
        "stderr": _truncate(stderr.decode(errors="replace")),
    }


TOOLS = [
    {
        "type": "function",
        "name": "brave_search",
        "description": "Search the web with Brave Search. Returns titles, URLs and snippets.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "bash",
        "description": (
            "Execute a bash command in a persistent working directory and return "
            "exit code, stdout and stderr. Use it to fetch pages (curl), run code, "
            "inspect or create files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The bash command to run."},
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "save_memory",
        "description": (
            "Save one fact about the user to long-term memory. Saving under an "
            "existing name overwrites that memory: to add detail, recall it first "
            "and save the merged text. Don't save what the index already has, "
            "details of the current task, or things you can look up again."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": (
                        "Kebab-case slug describing the fact, e.g. user-lives-in-berlin. "
                        "Use a new name when the fact replaces an old one."
                    ),
                },
                "description": {"type": "string", "description": "One line, shown in the memory index."},
                "type": {
                    "type": "string",
                    "enum": list(MEMORY_TYPES),
                    "description": (
                        "user: who they are and what they like. feedback: how they want "
                        "you to work. project: their work, plans, deadlines. "
                        "reference: URLs and docs."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "The fact. Use absolute dates (YYYY-MM-DD) and fix obvious typos. "
                        "For feedback and project, add **Why:** and **How to apply:** lines. "
                        "Link related memories with [[name]]."
                    ),
                },
            },
            "required": ["name", "description", "type", "content"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "recall_memory",
        "description": "Read the full text of memories listed in the index.",
        "parameters": {
            "type": "object",
            "properties": {
                "names": {"type": "array", "items": {"type": "string"}, "description": "Memory names from the index."},
            },
            "required": ["names"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "delete_memory",
        "description": (
            "Delete a memory that is wrong, or that something the user just said "
            "replaces or contradicts: \"I moved to Munich\" replaces "
            "user-lives-in-berlin, \"only deathcore concerts\" replaces "
            "\"interested in metal concerts\". Call it in the same step as saving "
            "the replacement."
        ),
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Memory name from the index."}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
]

async def save_memory(name: str, description: str, type: str, content: str):
    """Create or overwrite a memory."""
    return MEMORY.save(name, description, type, content)


async def recall_memory(names: list[str]):
    """Read the full text of memories."""
    return MEMORY.recall(names)


async def delete_memory(name: str):
    """Delete a memory."""
    return MEMORY.delete(name)


TOOL_FUNCTIONS = {
    "brave_search": brave_search,
    "bash": bash,
    "save_memory": save_memory,
    "recall_memory": recall_memory,
    "delete_memory": delete_memory,
}


async def call_tool(name: str, args: dict):
    fn = TOOL_FUNCTIONS.get(name)
    if fn is None:
        return {"error": f"unknown tool {name}"}
    try:
        return await fn(**args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
