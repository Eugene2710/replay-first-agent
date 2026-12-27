# Replay First Agent

Read `docs/SPEC.md` for what to build, `docs/PLAN.md` for the steps and `docs/PROGRESS.md` for where we are.

## Commands
- Install: `uv sync`
- All checks: `./scripts/check.sh` (also runs automatically whenever you try to finish)
- One test file: `uv run pytest tests/test_samples.py`
- Desktop tests need the container: mark them `@pytest.mark.desktop`; `check.sh` skips them

## How to work here
1. Think before coding: state your assumptions. If something is unclear, ask instead of picking silently.
2. Simplicity first: write the least code that passes the step's finish check. No features for later steps.
3. Surgical changes: touch only what the step needs. Mention unrelated problems, do not fix them.
4. Work towards the finish check: write the failing test first, then make it pass.
5. Do not guess how a library, an API or GnuCash behaves. Run it or read its documentation, and say which you did.
6. When reporting, show the command and its output. Say plainly what was not tested.

## Git workflow
One branch per step, merged to `main` through a pull request. Never commit straight to `main`.
1. Before editing, ask the owner to confirm that the last pull request is merged and `main` is pulled, then create a branch such as `step-2-rules-and-verifier`.
2. When the checks pass, Claude runs `git add` for one commit at a time and suggests a concise message for each commit.
3. The owner reviews, commits, pushes, opens the pull request and merges it. Claude never does these, but drafts the pull request description.

## Code conventions
- Type hints on every function, including tests. mypy runs in strict mode.
- No lambda functions. Use small named functions.
- Every file starts with a docstring saying what it is for. Public functions have one too.
- Comments explain why, not what. They are required at: step matching, safety checks, the verifier, the agent loop and timing waits.
- Money is `Decimal`, built from text. Never `float`.
- Spell names out in full: `invoice_number`, not `inv_no`.

## Gotchas
- The project's key is `AGENT_ANTHROPIC_API_KEY`. Never rename it to `ANTHROPIC_API_KEY`: Claude Code would pick that up and bill the API instead of the subscription.
- The owner is learning this to explain it in interviews. Prefer readable code to clever code.
- This repository will be public. Made-up data only, and no employer or company names.
