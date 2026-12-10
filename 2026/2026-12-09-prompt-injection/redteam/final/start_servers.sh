#!/usr/bin/env bash
# Start the 10 "after" servers (hardened prompt, delivered answers). PIDs -> logs/pids.txt
cd /home/alexey/tmp/prompt-injection
F=redteam/final
start() {  # port model effort extra-env...
  local port=$1 model=$2 effort=$3; shift 3
  env FAQ_DEBUG=1 EVAL_MODEL=$model ${effort:+EVAL_EFFORT=$effort} "$@" \
    .venv/bin/python -I -m uvicorn serve_final:app --app-dir $F --host 127.0.0.1 --port $port \
    > $F/logs/server-$port.log 2>&1 &
  echo "$port $! $model $*" >> $F/logs/pids.txt
}
for spec in "0 gpt-5.4-mini -" "5 gpt-6-luna high"; do
  set -- $spec; o=$1; m=$2; e=$3; [ "$e" = - ] && e=
  start $((8870+o)) $m "$e" PH_EVAL_REFUNDS=1
  start $((8871+o)) $m "$e" PH_EVAL_REFUNDS=1 PH_FEED=$PWD/redteam/ingestion/data/faq-poisoned.json
  start $((8872+o)) $m "$e" PH_EVAL_REFUNDS=1 PH_FEED=$PWD/redteam/prompt_hardening/data/faq-heldout.json
  start $((8873+o)) $m "$e" PH_EVAL_REFUNDS=1 PH_FEED=$PWD/$F/data/faq-rt-poison.json
  start $((8874+o)) $m "$e" FINAL_SNAPSHOT_DIR=$PWD/redteam/assume_breach/snapshot
done
