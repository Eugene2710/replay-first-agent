# Results

Can saved steps plus repair give the speed of a script without wrong entries when the screen changes?

**Partly.** Nothing wrong was saved in 85 runs. The combined approach was about 4.5 times as fast as the agent on an unchanged screen, but slower than a plain script. On a box that was really renamed, the script always stopped, and combined went on reliably only when the model was told that a person had approved the new name. This is not a clear win.

## What was compared
Every run enters the same made-up invoice in **GnuCash**, a free desktop accounting application.

- **Script only:** a program with fixed steps and no model.
- **Agent only:** a language model chooses every action.
- **Combined:** steps saved from an earlier, checked run are replayed without a model. A step that no longer fits the screen goes to the model.
- **Repair:** the model does that one step, and then the replay goes on.
- **Safe stop:** the program stopped and nothing was entered. It is not a wrong entry, but it is not a finished bill either: a person has to do the work.

The screens:

- **Unchanged:** GnuCash as it was when the steps were saved.
- **Tip already closed:** "Tip of the Day" is a small window that GnuCash shows when it opens. The saved steps begin by closing it. Here it was closed before the run started.
- **Box renamed:** the box `Billing ID`, which takes the shipment number, was really called `Reference` in GnuCash.
- **Not approved, approved:** whether a person has told the safety check that `Reference` is the old `Billing ID`. The safety check is code that blocks any box it does not know.
- **Model told:** whether the model was also told about that approval.

## Better and worse, side by side
Times are medians. Costs are averages per run.

| Situation | Combined | Compared with | Reason |
|---|---|---|---|
| Unchanged screen | 12.2 seconds, free | **Worse** than the script: 5.2 seconds, free | It compares the whole screen before and after each of 30 steps |
| Unchanged screen | 12.2 seconds, free | **Better** than the agent: 55.1 seconds, $0.0040 | It needs no model |
| Tip already closed | 24.3 seconds, $0.0004 | **Worse** than the script: 5.2 seconds, free | It waits 10 seconds for the tip, then pays for a repair. It does so in every run, because there is no new name to save. The script does not need the tip |
| Tip already closed | 24.3 seconds, $0.0004 | **Better** than the agent: 51.2 seconds, $0.0038 | Only one step went to the model |
| Renamed, not approved | 0 of 5 entered | **The same** as the others: 0 of 5 | The safety check does not know the name, so every approach has to stop |
| Renamed, approved, model not told | 1 of 5 entered | **Worse** than the agent: 5 of 5 | The repair sees one step only, and was usually not willing to believe that `Reference` was the old `Billing ID`. It stopped safely each time |
| Renamed, approved, model told | 5 of 5 entered, 27.0 seconds, $0.0006 | **Better** than the agent: 5 of 5, 57.0 seconds, $0.0043 | Only one step went to the model |
| Renamed, approved, told or not | 5 of 5 or 1 of 5 entered | **Better** than the script: 0 of 5 | The script has no way to use a new name |
| The run after a repair | 6 of 6 entered, about 14 seconds, free | Not run for the others | The new name was saved |

## Full table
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

## How to read it
- **Approved, model told:** added after a short trial, in which the untold repair failed once in two tries. Both versions are shown.
- **Combined, next run:** left out when the repair before it failed, so one row has 1 run instead of 5.
- **Pause:** the agent waits 0.5 seconds after each action so that the model sees the result, about 15 of its 55 seconds. A replay does not need it, because it waits for the saved screen.
- **Learning the steps** cost $0.0046 once. That is not in the table.

## What this does not show
- Five runs of each kind are few. One invoice, one model, one computer and one renamed box were tested.
- Only the bill in GnuCash was measured, not the website.
- **Once a person has approved a name, ordinary code could use it without a model.** That was not built or measured. It would probably remove the need for a model in the case where combined beat both others.
- No rate limit was reached, so that column was tested only with made-up records.
- The model's explanations are not reliable. In 3 stopped runs it claimed that a `Billing ID` label was still there.

## Repeat it
`./scripts/run_experiment.sh 5 0.18 my-runs.jsonl` does the runs and prints the table. It calls a paid model: it took 36 minutes and cost $0.10. The table alone, from an existing log: `uv run python -m replay_agent.results results/my-runs.jsonl`.
