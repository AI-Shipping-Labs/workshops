"""Memory eval: replay conversations and check what the agent remembered.

Each case in evals/cases/*.yaml describes:

    about:        what the case tests, in plain words
    memories:     what the agent already remembers before the conversation
    conversation: the user's messages, sent one after another
    expect:       what should be true afterwards

Expectations:

    saved:      facts that must be in memory afterwards        (judged by a model)
    forbidden:  facts that must NOT be in memory afterwards    (judged by a model)
    answer:     statements about the agent's last answer       (judged by a model)
    deleted:    memory names that must be gone                 (checked in code)
    kept:       memory names that must still exist             (checked in code)
    recalled:   memory names the agent must read with recall_memory
    unchanged:  true if nothing may be saved or deleted

For every run the report shows the memory before, the conversation with the
agent's tool calls, the memory after (+ saved, - deleted), and each check.

    make eval                         # every case once
    make eval RUNS=3 CASE=moved       # one case, three runs
    uv run python evals/memory_eval.py --runs 3 --quiet

Runs use a throwaway memory directory, so memories/ is never touched. A
Markdown copy of the report goes to evals/reports/.
"""

import argparse
import asyncio
import json
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = Path(__file__).resolve().parent / "cases"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from openai import AsyncOpenAI  # noqa: E402

import agent  # noqa: E402
from renderer import BaseRenderer  # noqa: E402
from tools import MEMORY  # noqa: E402

JUDGE_MODEL = agent.MODEL_NAME


# ----- running a case -----


class TraceRenderer(BaseRenderer):
    """Records every tool call with its result."""

    def __init__(self):
        self.calls: list[dict] = []

    async def handle_tool_call(self, payload):
        self.calls.append({"name": payload["name"], "arguments": payload["arguments"], "result": None})

    async def handle_tool_result(self, payload):
        for call in reversed(self.calls):
            if call["name"] == payload["name"] and call["result"] is None:
                call["result"] = payload["result"]
                break


@dataclass
class Turn:
    user: str
    calls: list[dict]
    answer: str


@dataclass
class Run:
    before: list[dict]
    after: list[dict]
    turns: list[Turn]
    checks: list[tuple[bool, str, str]] = field(default_factory=list)  # (passed, check, detail)

    @property
    def passed(self) -> bool:
        return all(ok for ok, _, _ in self.checks)


def load_cases(pattern: str | None) -> list[tuple[str, dict]]:
    cases = []
    for path in sorted(CASES_DIR.glob("*.yaml")):
        if pattern and pattern not in path.stem:
            continue
        cases.append((path.stem, yaml.safe_load(path.read_text())))
    return cases


def seed_memory(memories: list[dict]) -> None:
    """Point the agent's MEMORY at a fresh directory holding only these memories."""
    MEMORY.__init__(tempfile.mkdtemp(prefix="memory-eval-"))
    for m in memories:
        MEMORY.save(m["name"], m["description"], m["type"], m.get("content") or m["description"])


async def run_case(client: AsyncOpenAI, case: dict) -> Run:
    seed_memory(case.get("memories") or [])
    before = MEMORY.all()
    history: list[dict] = []
    turns = []
    for message in case["conversation"]:
        renderer = TraceRenderer()
        try:
            answer = await agent.run_agent(client, message, renderer, history)
        except Exception as e:  # an API error fails this run, not the whole eval
            turns.append(Turn(message, renderer.calls, f"(crashed: {type(e).__name__}: {e})"))
            run = Run(before=before, after=MEMORY.all(), turns=turns)
            run.checks = [(False, "agent ran", f"{type(e).__name__}: {e}")]
            return run
        turns.append(Turn(message, renderer.calls, answer))
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": answer}]
    run = Run(before=before, after=MEMORY.all(), turns=turns)
    run.checks = await check(client, case.get("expect") or {}, run)
    return run


# ----- checks -----


JUDGE_INSTRUCTIONS = """
You check an AI agent's long-term memory after a conversation. Today is {today}.
Calendar for the next two weeks: {calendar}.

You get the agent's memories after the conversation, its last answer, and a
numbered list of statements. For each statement decide whether it is true:

- [memory]: true if the memories, read together, state or clearly imply this
  as currently true. Something the memories describe as past or replaced
  ("used to", "gave up on", "moved away from") does not count.
- [answer]: true if the agent's last answer satisfies this.

Only judge whether the statement is true. Don't consider whether it's good
or bad for it to be true. Wording can differ, meaning must match. Give a
short reason that names the memory or quotes the answer.
""".strip()

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "true": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "true", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["verdicts"],
    "additionalProperties": False,
}


def memory_lines(memories: list[dict]) -> str:
    if not memories:
        return "(no memories)"
    return "\n\n".join(
        f"[{m['name']}] ({m['type']}) {m['description']}\n{m['content']}" for m in memories
    )


def calendar(days: int = 14) -> str:
    today = date.today()
    return ", ".join(f"{today + timedelta(d):%a %Y-%m-%d}" for d in range(1, days + 1))


async def judge(client: AsyncOpenAI, statements: list[tuple[str, str]], run: Run) -> list[tuple[bool, str]]:
    """statements: (kind, text) with kind "memory" or "answer". Returns (is_true, reason)."""
    numbered = "\n".join(f"{i}. [{kind}] {text}" for i, (kind, text) in enumerate(statements, 1))
    prompt = (
        f"MEMORIES AFTER THE CONVERSATION:\n\n{memory_lines(run.after)}\n\n"
        f"AGENT'S LAST ANSWER:\n\n{run.turns[-1].answer}\n\n"
        f"STATEMENTS:\n\n{numbered}"
    )
    response = await client.responses.create(
        model=JUDGE_MODEL,
        instructions=JUDGE_INSTRUCTIONS.format(today=date.today().strftime("%A, %Y-%m-%d"), calendar=calendar()),
        input=prompt,
        text={"format": {"type": "json_schema", "name": "verdicts", "schema": JUDGE_SCHEMA, "strict": True}},
    )
    verdicts = {v["id"]: v for v in json.loads(response.output_text)["verdicts"]}
    return [
        (verdicts[i]["true"], verdicts[i]["reason"]) if i in verdicts else (None, "judge gave no verdict")
        for i in range(1, len(statements) + 1)
    ]


async def check(client: AsyncOpenAI, expect: dict, run: Run) -> list[tuple[bool, str, str]]:
    before = {m["name"] for m in run.before}
    after = {m["name"] for m in run.after}
    recalled = {
        name
        for turn in run.turns
        for call in turn.calls
        if call["name"] == "recall_memory"
        for name in call["arguments"].get("names", [])
    }
    checks = []

    old = {m["name"]: m for m in run.before}
    new = {m["name"]: m for m in run.after}
    for name in expect.get("deleted", []):
        if name not in after:
            detail = "gone"
        elif name in old and new[name] != old[name]:
            detail = f"still in memory, rewritten in place: {new[name]['description']}"
        else:
            detail = "still in memory, untouched"
        checks.append((name not in after, f"deleted: {name}", detail))
    for name in expect.get("kept", []):
        checks.append((name in after, f"kept: {name}", "still in memory" if name in after else "was deleted"))
    for name in expect.get("recalled", []):
        checks.append((name in recalled, f"recalled: {name}", "recall_memory read it" if name in recalled else "never recalled"))
    if expect.get("unchanged"):
        changed = sorted(after ^ before) + [
            m["name"] for m in run.after if m["name"] in before and m not in run.before
        ]
        checks.append((not changed, "unchanged", "memory is the same" if not changed else f"changed: {', '.join(changed)}"))

    # The judge only says whether each statement is true; whether that's a
    # pass is decided here, so "forbidden" never needs a negated question.
    expected = (
        [("saved", "memory", s, True) for s in expect.get("saved", [])]
        + [("forbidden", "memory", s, False) for s in expect.get("forbidden", [])]
        + [("answer", "answer", s, True) for s in expect.get("answer", [])]
    )
    if expected:
        statements = [(kind, text) for _, kind, text, _ in expected]
        try:
            verdicts = await judge(client, statements, run)
        except Exception as e:
            verdicts = [(None, f"judge error: {type(e).__name__}: {e}")] * len(statements)
        for (label, _, text, want), (is_true, reason) in zip(expected, verdicts):
            checks.append((is_true is want, f"{label}: {text}", reason))
    return checks


# ----- report -----


def short(value, limit=160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def describe_call(call: dict) -> str:
    args, result = call["arguments"], call["result"]
    error = f"  ✗ {short(result['error'], 120)}" if isinstance(result, dict) and "error" in result else ""
    if call["name"] == "save_memory":
        return f"save_memory   {args.get('name')} ({args.get('type')}): {args.get('description')}{error}"
    if call["name"] == "delete_memory":
        return f"delete_memory {args.get('name')}{error}"
    if call["name"] == "recall_memory":
        return f"recall_memory {', '.join(args.get('names', []))}{error}"
    if call["name"] == "brave_search":
        return f"brave_search  {args.get('query')}{error}"
    if call["name"] == "bash":
        return f"bash          $ {short(args.get('command', ''), 100)}{error}"
    return f"{call['name']} {short(args)}{error}"


def format_run(case_name: str, case: dict, run: Run, run_no: int, runs: int) -> str:
    out = []
    status = "PASS" if run.passed else "FAIL"
    title = f"{case_name}" + (f"  (run {run_no}/{runs})" if runs > 1 else "")
    out.append(f"━━ {title}  {status}")
    out.append(short(case.get("about", ""), 400))
    out.append("")
    out.append("Memory before:")
    out += [f"  {m['name']} ({m['type']}): {m['description']}" for m in run.before] or ["  (empty)"]
    out.append("")
    out.append("Conversation:")
    for turn in run.turns:
        out.append(f"  user:  {turn.user}")
        out += [f"    → {describe_call(c)}" for c in turn.calls]
        out.append(f"  agent: {short(turn.answer, 300)}")
    out.append("")
    out.append("Memory after:")
    before = {m["name"]: m for m in run.before}
    after = {m["name"]: m for m in run.after}
    lines = []
    for name, m in after.items():
        mark = "+" if name not in before else ("~" if m != before[name] else " ")
        lines.append(f"  {mark} {name} ({m['type']}): {m['description']}")
        if mark != " " and m["content"] != m["description"]:
            lines += [f"        | {line}" for line in m["content"].splitlines() if line.strip()]
        if mark == "~":
            was = before[name]
            lines.append(f"        was ({was['type']}): {was['description']}")
    lines += [f"  - {name}" for name in before if name not in after]
    out += lines or ["  (empty)"]
    out.append("")
    out.append("Checks:")
    out += [f"  {'✓' if ok else '✗'} {label} — {detail}" for ok, label, detail in run.checks]
    return "\n".join(out)


async def main():
    parser = argparse.ArgumentParser(description="Replay memory cases and check what the agent remembered.")
    parser.add_argument("--runs", type=int, default=1, help="runs per case (default 1)")
    parser.add_argument("--case", help="only cases whose file name contains this")
    parser.add_argument("--quiet", action="store_true", help="print details only for failed runs (the report has all)")
    args = parser.parse_args()

    cases = load_cases(args.case)
    if not cases:
        sys.exit(f"no cases match {args.case!r} in {CASES_DIR}")

    client = AsyncOpenAI()
    REPORTS_DIR.mkdir(exist_ok=True)
    started = datetime.now()
    path = REPORTS_DIR / f"{started:%Y-%m-%d-%H%M%S}.md"
    report: list[str] = []
    results: dict[str, list[Run]] = {}

    def summary() -> str:
        lines = []
        for name, runs in results.items():
            ok = sum(r.passed for r in runs)
            lines.append(f"  [{ok}/{len(runs)}] {name}")
            failed = Counter(label for r in runs for passed, label, _ in r.checks if not passed)
            lines += [f"          ✗ {label}" + (f"  ({n}×)" if len(runs) > 1 else "") for label, n in failed.items()]
        total = sum(len(runs) for runs in results.values())
        passed = sum(r.passed for runs in results.values() for r in runs)
        return "Summary:\n" + "\n".join(lines) + f"\n\nTOTAL {passed}/{total} runs passed"

    def write_report() -> None:
        # rewritten after every run, so an interrupted eval still leaves a report
        path.write_text(
            f"# Memory eval {started:%Y-%m-%d %H:%M}\n\n"
            f"Model: {agent.MODEL_NAME}, runs per case: {args.runs}\n\n"
            f"```\n{summary()}\n```\n\n"
            + "".join(f"```\n{r}\n```\n\n" for r in report)
        )

    for name, case in cases:
        results[name] = []
        for run_no in range(1, args.runs + 1):
            run = await run_case(client, case)
            results[name].append(run)
            text = format_run(name, case, run, run_no, args.runs)
            report.append(text)
            write_report()
            if args.quiet and run.passed:
                print(f"━━ {name}" + (f"  (run {run_no}/{args.runs})" if args.runs > 1 else "") + "  PASS\n", flush=True)
            else:
                print(text, end="\n\n", flush=True)

    print(summary())
    print(f"\nReport: {path.relative_to(ROOT)}")
    all_passed = all(r.passed for runs in results.values() for r in runs)
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    asyncio.run(main())
