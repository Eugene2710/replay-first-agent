# Two-minute demo

Everything on the screen is made up. One command calls the paid model, for about $0.0003.

## Before you start
1. Start the container and put an API key in `.env`, as in the [README](../README.md).
2. Load the original steps. This replaces the steps in `runs/steps.db`:

   ```bash
   docker compose exec desktop python -m replay_agent.load_steps
   ```

3. Open <http://localhost:6080/vnc.html>, press **Connect**, and put it beside a terminal. Do not move the mouse in the viewer.
4. Open the "The answer" section of the README in another tab.

If you record it, do not show `.env` or other windows.

## 0:00 The problem
Say: "Some applications can only be used through their screen. A script is fast, but stops when the screen changes. An AI agent adapts, but is slow. I tried combining them: replay steps that worked before, and ask a model only for a step that no longer fits."

## 0:15 An invoice that charges too much
```bash
docker compose exec desktop python -m replay_agent.workflow INV-204
```

Point at `"outcome": "disputed"`. Say: "The price check is ordinary code. It is $32.50 too much, so GnuCash, the accounting application, is not even opened."

## 0:25 Replay without a model
```bash
docker compose exec desktop python -m replay_agent.workflow INV-205
```

This takes about 20 seconds. While it types, say: "These steps were saved from another invoice. It checks the screen before and after each one. At the end, code reads the saved file and compares it with the invoice."

Point at `"success": true` and `"model_calls": 0`.

## 0:55 The website changes
```bash
docker compose exec desktop python -m replay_agent.workflow INV-205 --renamed-button
```

This takes about 3 seconds. Say: "The search button now has another name. The saved step cannot find it, so the run stops. It does not guess, and GnuCash is not opened." Point at `stop_reason`.

## 1:10 Repair one step
```bash
docker compose exec desktop python -m replay_agent.workflow INV-205 --renamed-button --repair
```

This takes about 20 seconds. Say: "Now only that one step goes to the model. The rest is replayed." Point at `model_calls` and `cost_dollars`.

## 1:45 The honest result
Show the table in the README. Say: "No wrong entry in 81 runs. But it is not a clear win: on an unchanged screen the plain script is still faster. When a box in GnuCash was renamed, combined was reliable only if the model was told that a person had approved the new name. And with an approved name, ordinary code might not need a model at all. I did not build or measure that."

## Afterwards
Load the original steps again, because the repair saved the new button name.
