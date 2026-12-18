"""Run every case in evals.yaml through the RAG pipeline and judge the answers.

Usage:
    uv run python run_evals.py [evals.yaml]
    uv run python run_evals.py --id 89d940563b [--id OTHER ...]
"""
import argparse
import os
import sys
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

import rag

load_dotenv()

DEFAULT_PATH = Path(__file__).parent / "evals.yaml"


def prepare_jev_request(question, expected_answer, answer):
    jev_prompt = {
        "correct": {
            "type": "choice",
            "instructions": "Compare answer with expected_answer. Judge meaning, not wording.",
            "criteria": {
                "good": "The answer says the same thing as the expected answer.",
                "bad": "The answer is wrong, incomplete, or says it does not know.",
            },
        }
    }

    request = {
        "model": "~typesafe/jev-latest",
        "state": {
            "question": question,
            "expected_answer": expected_answer,
            "answer": answer,
        },
        "questions": jev_prompt,
    }

    return request


def jev_request(request):
    api_key = os.environ["OPENROUTER_API_KEY"]

    response = requests.post(
        "https://openrouter.ai/api/alpha/decisions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=request,
    )
    response.raise_for_status()

    return response.json()["answers"]["correct"]["choice"]


def judge(question, expected_answer, answer):
    request = prepare_jev_request(question, expected_answer, answer)
    return jev_request(request)


def run_case(case):
    answer = rag.rag(case["question"])
    verdict = judge(case["question"], case["expected_answer"], answer)
    return {"id": case["id"], "answer": answer, "verdict": verdict}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--id", action="append", dest="ids", metavar="ID",
                        help="run only the case with this id (repeatable)")
    args = parser.parse_args()

    cases = yaml.safe_load(args.path.read_text(encoding="utf-8"))
    if args.ids:
        known = {c["id"] for c in cases}
        missing = [i for i in args.ids if i not in known]
        if missing:
            sys.exit(f"unknown case id(s): {', '.join(missing)}")
        cases = [c for c in cases if c["id"] in args.ids]

    results = []
    for case in cases:
        result = run_case(case)
        results.append(result)

        print(f"[{result['verdict']:4}] {case['id']}  {case['question']}")
        print(f"       expected: {case['expected_answer']}")
        print(f"       actual:   {result['answer']}")

    passed = sum(r["verdict"] == "good" for r in results)
    print(f"\n{passed}/{len(results)} passed")

    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
