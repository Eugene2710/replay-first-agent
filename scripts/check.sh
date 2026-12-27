#!/usr/bin/env bash
# Runs every check that needs no container. Claude Code runs this whenever it tries to finish.
# Exit code 2 tells Claude Code "not done yet"; the output goes to stderr so Claude can read it.
cd "$(dirname "$0")/.." || exit 2
{
  uv run --quiet ruff check . &&
  uv run --quiet black --check . &&
  uv run --quiet mypy &&
  uv run --quiet pytest --quiet -m "not desktop"
} 1>&2 || { echo "Checks failed. Fix the problem above, then run ./scripts/check.sh again." 1>&2; exit 2; }
