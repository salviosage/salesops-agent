#!/usr/bin/env sh
# Runs the documented commands and saves their output in examples/:
# a normal question, an approved email and a rejected email.
set -e

rm -rf examples
mkdir -p examples/logs examples/traces
uv run salesops-agent init-db

ask() {  # ask <name> "<question>" [--approval approve|reject]
  name=$1 question=$2
  shift 2
  echo "\$ uv run salesops-agent ask \"$question\" $*" > "examples/$name.txt"
  uv run salesops-agent ask "$question" "$@" >> "examples/$name.txt" 2>&1
  id=$(grep "^run_id:" "examples/$name.txt" | cut -d' ' -f2)
  grep "$id" logs/runs.jsonl >> examples/logs/runs.jsonl
  cp "traces/$id.json" examples/traces/
}

cp data/email_outbox.json examples/outbox_before.json

ask ask "Summarize the current sales pipeline by stage"

ask email_approve "Draft and send a follow-up email to TechStart Inc about their renewal" --approval approve
cp data/email_outbox.json examples/outbox_after_approve.json

ask email_reject "Draft and send a follow-up email to GlobalRetail Ltd about their renewal" --approval reject
cp data/email_outbox.json examples/outbox_after_reject.json

# put the sample outbox back
cp examples/outbox_before.json data/email_outbox.json
