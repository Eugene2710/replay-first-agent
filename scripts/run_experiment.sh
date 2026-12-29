#!/usr/bin/env bash
# Runs the experiment in a container of its own, so that nothing in runs/ is touched.
# It calls the real model and costs money. Nothing else should run meanwhile: it measures time.
# Usage: ./scripts/run_experiment.sh RUNS BUDGET LOG_NAME, such as: 5 0.20 experiment.jsonl
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p results
docker compose build desktop
docker compose run --detach --rm --name replay-experiment \
    --volume "$PWD/results:/project/results" desktop
trap 'docker stop --time 2 replay-experiment > /dev/null' EXIT

# The desktop needs a moment before a program can use it.
until docker exec replay-experiment pgrep --exact gnucash > /dev/null; do sleep 1; done
sleep 5
docker exec replay-experiment python -m replay_agent.experiment \
    --runs "$1" --budget "$2" --log "results/$3"

uv run python -m replay_agent.results "results/$3"
