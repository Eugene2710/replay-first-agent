# Results

Can saved steps plus repair give the speed of a script without wrong entries when the screen changes?

**Partly.** Nothing wrong was saved in 85 runs. The combined approach was about 4.5 times as fast as the agent on an unchanged screen, but slower than a plain script. On a box that was really renamed, the script always stopped, and combined went on reliably only when the model was told that a person had approved the new name.

## Table
Measured on 29 December 2026 with Claude Haiku 5.5, INV-205 and a fresh book for every run, one run at a time.

| Screen | Approach | Runs | Entered | Safe stops | Saved but not finished | Wrong entries | Unknown | Seconds when entered | Seconds when not entered | Rate-limit seconds, all runs | Model calls per run | Cost per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| unchanged | script only | 5 | 5 | 0 | 0 | 0 | 0 | 5.2 (4.8 to 5.3) | - | 0.0 | 0.0 | $0.00000 |
| unchanged | agent only | 5 | 5 | 0 | 0 | 0 | 0 | 55.1 (48.9 to 59.3) | - | 0.0 | 25.6 | $0.00396 |
| unchanged | combined | 5 | 5 | 0 | 0 | 0 | 0 | 12.2 (11.6 to 13.9) | - | 0.0 | 0.0 | $0.00000 |
| tip already closed | script only | 5 | 5 | 0 | 0 | 0 | 0 | 5.2 (5.0 to 5.2) | - | 0.0 | 0.0 | $0.00000 |
| tip already closed | agent only | 5 | 5 | 0 | 0 | 0 | 0 | 51.2 (48.0 to 54.1) | - | 0.0 | 22.0 | $0.00375 |
| tip already closed | combined | 5 | 5 | 0 | 0 | 0 | 0 | 24.3 (23.7 to 25.6) | - | 0.0 | 1.2 | $0.00040 |
| box renamed, not approved | script only | 5 | 0 | 5 | 0 | 0 | 0 | - | 11.3 (11.2 to 11.5) | 0.0 | 0.0 | $0.00000 |
| box renamed, not approved | agent only | 5 | 0 | 5 | 0 | 0 | 0 | - | 25.3 (15.6 to 28.9) | 0.0 | 7.2 | $0.00165 |
| box renamed, not approved | combined | 5 | 0 | 5 | 0 | 0 | 0 | - | 18.3 (15.3 to 22.8) | 0.0 | 2.4 | $0.00109 |
| box renamed, approved | script only | 5 | 0 | 5 | 0 | 0 | 0 | - | 11.4 (11.3 to 11.5) | 0.0 | 0.0 | $0.00000 |
| box renamed, approved | agent only | 5 | 5 | 0 | 0 | 0 | 0 | 54.9 (54.4 to 68.8) | - | 0.0 | 25.8 | $0.00448 |
| box renamed, approved | combined | 5 | 1 | 4 | 0 | 0 | 0 | 30.7 (30.7 to 30.7) | 17.3 (15.8 to 19.5) | 0.0 | 2.2 | $0.00068 |
| box renamed, approved, model told | script only | 5 | 0 | 5 | 0 | 0 | 0 | - | 11.4 (11.3 to 11.4) | 0.0 | 0.0 | $0.00000 |
| box renamed, approved, model told | agent only | 5 | 5 | 0 | 0 | 0 | 0 | 57.0 (52.5 to 67.5) | - | 0.0 | 26.0 | $0.00425 |
| box renamed, approved, model told | combined | 5 | 5 | 0 | 0 | 0 | 0 | 27.0 (26.3 to 28.3) | - | 0.0 | 2.8 | $0.00060 |
| box renamed, approved, model told | combined, next run | 5 | 5 | 0 | 0 | 0 | 0 | 14.1 (12.7 to 15.5) | - | 0.0 | 0.0 | $0.00000 |
| box renamed, approved | combined, next run | 1 | 1 | 0 | 0 | 0 | 0 | 12.7 (12.7 to 12.7) | - | 0.0 | 0.0 | $0.00000 |

Seconds are the median, with the fastest and slowest run in brackets, and
without the time spent waiting for a rate limit.

## Where the combined approach did worse
- **Unchanged screen:** 12.2 seconds, against 5.2 for the script. It compares the whole screen before and after each of 30 steps.
- **Tip already closed:** the script does not care and took 5.2 seconds. Combined first waits 10 seconds for the tip, then pays for a repair, and does so in every run because there is no new name to save.
- **Approved name, model not told:** combined entered 1 of 5 bills, and the agent 5 of 5. The repair sees one step only, and was usually not willing to believe that `Reference` was the old `Billing ID`. It stopped safely each time.

## Where it did better
- **Approved name, model told:** 5 of 5 entered in 27.0 seconds for $0.0006, against 57.0 seconds and $0.0043 for the agent. The script stopped every time.
- **The run after a repair:** 6 of 6 entered in about 14 seconds with no model call.

## How to read it
- **Safe stop:** nothing was entered, and a person has to do it. It is not a wrong entry, but it is not a finished bill either.
- **New name not approved:** every approach has to stop, because the safety check does not know the name.
- **Approved, model told:** added after a short trial, in which the untold repair failed once in two tries. Both versions are shown.
- **Combined, next run:** left out when the repair before it failed, so one row has 1 run instead of 5.
- **Pause:** the agent waits 0.5 seconds after each action so that the model sees the result, about 15 of its 55 seconds. A replay does not need it, because it waits for the saved screen.
- **Learning the steps** cost $0.0046 once. That is not in the table.

## What this does not show
- Five runs of each kind are few. One invoice, one model, one computer and one renamed box were tested.
- Only the bill in GnuCash was measured, not the website.
- Once a person has approved a name, ordinary code could use it without a model. That was not built or measured.
- No rate limit was reached, so that column was tested only with made-up records.
- The model's explanations are not reliable. In 3 stopped runs it claimed that a `Billing ID` label was still there.

## Repeat it
`./scripts/run_experiment.sh 5 0.18 my-runs.jsonl` does the runs and prints the table. It took 36 minutes and cost $0.10. The table alone, from an existing log: `uv run python -m replay_agent.results results/my-runs.jsonl`.
