"""Reconstruct threads from logs/events.jsonl and build an evaluation set.

Rule: a teacher message after the bot's reply means the bot was wrong
(or had no answer) and the teacher's text is the ground truth.
An uncorrected bot answer is assumed right, but is not emitted here.
"""
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
LOG_PATH = ROOT / "logs" / "events.jsonl"
OUT_PATH = ROOT / "eval_cases.jsonl"

NO_ANSWER = "i couldn't find this in the faq"


def load_events(path=LOG_PATH):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def group_threads(events):
    threads = defaultdict(list)
    for e in events:
        threads[e["thread_id"]].append(e)
    for msgs in threads.values():
        msgs.sort(key=lambda e: e["ts"])
    return threads


def is_no_answer(text):
    return NO_ANSWER in text.lower()


def build_case(thread_id, msgs):
    question = msgs[0]
    bots = [m for m in msgs if m["role"] == "bot"]
    if not bots:
        return None
    bot = bots[0]

    # teacher messages that came after the bot's reply
    teacher = [m for m in msgs if m["role"] == "teacher" and m["ts"] > bot["ts"]]
    if not teacher:
        return None  # accepted (right) or still unresolved: not a case

    return {
        "thread_id": thread_id,
        "kind": "unanswered" if is_no_answer(bot["text"]) else "corrected",
        "question": question["text"],
        "asked_by": question["role"],
        "bot_answer": bot["text"],
        "expected_answer": "\n".join(m["text"] for m in teacher),
        "retrieved_ids": [r["id"] for r in bot.get("search_results", [])],
    }


def main():
    threads = group_threads(load_events())
    cases = [c for tid, msgs in threads.items() if (c := build_case(tid, msgs))]

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    print(f"{len(threads)} threads -> {len(cases)} eval cases")
    for c in cases:
        print(f"[{c['kind']:10}] {c['question']!r} -> {c['expected_answer']!r}")


if __name__ == "__main__":
    main()
