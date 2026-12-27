# Plan

One step per session. Start each session with an empty context and this prompt:

> Read CLAUDE.md, docs/SPEC.md, docs/PLAN.md and docs/PROGRESS.md. Work on the first unfinished step in docs/PROGRESS.md, and only that step.
>
> Before editing anything, tell me in short point form: what this step is for, your assumptions, anything unclear, the files you will touch, and how you will prove it works. Then wait for my OK.
>
> After my OK, build it test first. When every finish check passes, show me the commands and their output, and say what you did not test. Then update docs/PROGRESS.md, suggest a commit message, ask me the step's questions one at a time, and stop. Do not start the next step.

| # | Step | Finish check |
|---|---|---|
| 0 | **By hand.** Enter INV-203 yourself (`docs/BY_HAND.md`) | `check_bill.py` prints total 450.00 and posted |
| 1 | **Virtual desktop.** Docker container running GnuCash on a copy of the test book, viewable from the Mac | A test inside the container finds the `New Bill…` menu item by name |
| 2 | **Rules and verifier.** Price check, and comparing a saved bill with its invoice | Tests: INV-203 allowed, INV-204 blocked, a wrong amount, a missing bill and a duplicate all caught |
| 3 | **Desktop adapter.** Click by name, find a box beside its label, type and read back, read the status bar | Fills the New Bill window correctly, including the shipment number after the form moves |
| 4 | **Fixed script.** Enter one whole bill with no model. This is the "script only" approach | Verifier passes 5 times out of 5, each from a fresh book |
| 5 | **Agent loop.** The model chooses each action from a short list of tools, with limits on steps and cost. This is the "agent only" approach | Enters INV-203 and the verifier passes. The log shows calls, tokens, cost and seconds |
| 6 | **Save steps.** Turn a verified run into reusable steps with placeholders | Steps from INV-203 contain no INV-203 values. An unverified run saves nothing |
| 7 | **Replay.** Run saved steps, checking the screen before and after each one | Enters a different matching invoice with zero model calls. Stops when a control is missing |
| 8 | **Repair.** Send only the step that failed to the model, then continue | After one changed control: one step repaired, the rest replayed, verifier passes |
| 9 | **Browser.** Small carrier website and its adapter, using the same engine | The whole workflow runs from website to saved bill, with no GnuCash-specific code in the engine |
| 10 | **Experiment.** Three approaches, on unchanged and changed screens, several runs each | One command produces the results table from the run logs |
| 11 | **Write-up.** Results in the README and a two-minute demo | A stranger can run it from the README |
| 12 | **Mistral (optional).** Same invoices, instructions, tools and starting screen, with replay off | A second results table, with rate-limit waiting shown separately |

Steps 1 to 8 plus a small version of step 10 are enough to show someone.

## Questions to answer without notes
- **3:** Why did clicking a fixed position lose the shipment number without an error?
- **4:** What can a fixed script not handle?
- **5:** What does the model receive and return on each turn? What stops it running forever?
- **6:** Why save steps only after verification?
- **7:** How does the engine know a screen matches? What happens when it is wrong?
- **8:** Why send one step to the model instead of restarting the whole task?
- **10:** Where did the combined approach do worse?

## Extra review
Steps 2, 5, 7 and 8 decide whether a wrong entry can get through. Before committing them, use `/clear`, then ask:

> Use a subagent to review the uncommitted changes against docs/SPEC.md. Check that every requirement for this step is met and has a test. Report only gaps that affect correctness, and skip style.
