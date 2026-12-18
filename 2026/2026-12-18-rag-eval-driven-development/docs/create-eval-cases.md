# Create eval cases (weekly runbook)

Goal: turn new failures from the bot's logs into new cases in `evals.yaml`, but
**only cases that add something the eval set doesn't already cover**. A failing
case that duplicates an existing one is noise: skip it.

Run this about once a week. Everything below can be done by an agent.

## Files

| File | Role |
|---|---|
| `logs/events.jsonl` | Raw log written by `app.py` (one event per line, `ts` is epoch seconds). Never edit. |
| `new_threads.py` | Pulls the threads with new activity since the last run (the cursor). |
| `docs/eval_cursor.txt` | The cursor: timestamp up to which logs have been processed. Missing = start from 0. |
| `evals.yaml` | **The curated eval set.** This is the only file you add cases to. |
| `eval_cases.jsonl`, `build_eval.py` | Raw dump of all failures. Do not treat as the eval set. |
| `run_evals.py` | Runs the cases through `rag.py` and judges them. |
| `docs/eval-runs.md` | Log of past runs: what was added, what was skipped and why. Append to it at the end. |

## Steps

### 1. Pull new logs

```bash
uv run python new_threads.py > /tmp/new_threads.json   # or any scratch path
```

This reads the cursor from `docs/eval_cursor.txt`, reconstructs the threads
(question, bot reply, teacher follow-ups) and prints every thread with an event
newer than the cursor. Use `--since <ts>` to override the cursor.

Note the `until` value in the output. You need it in step 7.

On the very first run the cursor is 0, so you'll see all threads, including ones
already in `evals.yaml`. That's fine; step 3 filters them out.

### 2. Find the candidates

Read the reconstructed threads. A thread is a **candidate** only if the bot was
wrong, which means `candidate` is not null. That happens when a teacher wrote
after the bot's reply. Two kinds:

- `unanswered`: the bot said "I couldn't find this in the FAQ"; the teacher supplied the answer.
- `corrected`: the bot gave an answer; the teacher said it was wrong and gave the right one.

Ignore threads with no teacher follow-up. An uncorrected bot answer is assumed
right and is not a case. Teacher messages that only talk to the bot (`@bot`) or
are not about the answer are not corrections. Read the thread; don't go by
`candidate` alone.

### 3. Drop what we already have

For each candidate, compare it with every case in `evals.yaml`. Skip it if any
of these is true:

1. **Same thread**: its `thread_id` is already an `id` in `evals.yaml` (it was added in an earlier run).
2. **Same fact**: an existing case already tests the same fact or FAQ record, even if the student worded it differently.
   "How long do I have to review projects" and "how much time to grade my classmates" are the same case.
3. **Same failure, same cause**: an existing case already fails for the same reason on the same kind of question
   (for example, retrieval misses because the student uses words the FAQ doesn't). A second case that proves the same point adds nothing.
4. **Duplicate inside this batch**: two new candidates are the same as each other. Keep the clearest one.

To judge "same cause", look at `retrieved_ids` and run the existing set:

```bash
uv run python run_evals.py
```

If an existing failing case already covers it, skip the candidate.

A candidate **is new** when it brings at least one of:

- a fact or FAQ topic no existing case touches;
- a failure type the set doesn't have yet (wrong data in the FAQ, retrieval miss,
  question not in the FAQ at all, LLM adding or ignoring something in the context);
- a different kind of student wording that breaks something the existing cases don't.

When unsure whether it's new, don't add it; list it in the run log as "unsure"
and tell the user.

### 4. Write the new cases

Append to `evals.yaml`, in the same shape as the existing entries:

```yaml
- id: <thread_id>
  question: <the student's question, as asked, typos included>
  expected_answer: <teacher's answer, rewritten to stand on its own>
  kind: unanswered | corrected
```

- `expected_answer` must make sense without the bot's earlier reply. "No, it's 12" becomes "12".
- Use only what the teacher said. Don't invent details.
- Keep `id` = the `thread_id`, so step 3.1 works next time.
- Keep the "positive cases" block (`accepted`, `faq`) at the bottom; put new failures above it.

### 5. Check that every new case earns its place

```bash
uv run python run_evals.py --id <new_id> [--id <other_new_id> ...]
```

Each new case must **fail** right now. If it passes, the bot already handles it
(for example, the FAQ was fixed since): remove it. A case that fails shows a gap,
which is the point. A case that passes only duplicates what the positive cases test.

If a case fails because the *teacher* is wrong or the FAQ really is outdated,
stop and tell the user. Don't add a case whose expected answer you can't trust.

### 6. Log the run

Append a section to `docs/eval-runs.md`:

```markdown
## 2026-MM-DD (cursor <since> -> <until>)
- threads pulled: N, candidates: N
- added: <id> (<why it's new>), ...
- skipped: <id> (<which existing case covers it>), ...
- unsure: <id> (<why>)
```

### 7. Save the cursor (last step)

```bash
uv run python new_threads.py --set-cursor <until from step 1>
```

Use the `until` printed in step 1, not "now". Anything logged while you worked
is then picked up next week instead of being lost.

## Rules

- Never delete or rewrite existing cases without being asked.
- Never edit `logs/events.jsonl` or `faq.json` as part of this. Failures come from the logs; fixing the FAQ is a separate job.
- Fewer, distinct cases beat many similar ones. If the run adds nothing, say so, still log it and still save the cursor.
- Final message to the user: how many threads, how many candidates, what was added, and what was skipped as a duplicate (with the case that covers it).
