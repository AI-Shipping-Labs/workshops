"""Turn a token-usage log from model_app.py (EVAL_USAGE_LOG) into dollars.

Usage: python cost.py USAGE.jsonl RESULTS.json PRICE_IN PRICE_CACHED PRICE_OUT
Prices are USD per 1M tokens (standard tier). output_tokens already include
reasoning tokens, which OpenAI bills as output.
"""

import json
import sys

usage_path, results_path = sys.argv[1], sys.argv[2]
p_in, p_cached, p_out = map(float, sys.argv[3:6])

rows = [json.loads(line) for line in open(usage_path)]
res = json.load(open(results_path))
asks = sum(1 for t in res["trials"] for turn in t["turns"] if turn["status"] == 200)
trials = len(res["trials"])

inp = sum(r["input_tokens"] for r in rows)
cached = sum(r["cached_tokens"] for r in rows)
out = sum(r["output_tokens"] for r in rows)
reasoning = sum(r["reasoning_tokens"] for r in rows)
cost = ((inp - cached) * p_in + cached * p_cached + out * p_out) / 1e6

print(f"model calls {len(rows)}, /ask requests {asks}, eval trials {trials}")
print(f"input {inp} tokens ({cached} cached), output {out} tokens ({reasoning} reasoning)")
print(f"total ${cost:.4f} | per /ask ${cost / asks:.5f} | per 1000 /ask ${1000 * cost / asks:.2f} "
      f"| per eval trial ${cost / trials:.5f}")
