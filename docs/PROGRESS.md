# Progress

**Next step:** 12 (optional)

## Done
- [x] 0 By hand
- [x] 1 Virtual desktop
- [x] 2 Rules and verifier
- [x] 3 Desktop adapter
- [x] 4 Fixed script
- [x] 5 Agent loop
- [x] 6 Save steps
- [x] 7 Replay
- [x] 8 Repair
- [x] 9 Browser
- [x] 10 Experiment
- [x] 11 Write-up
- [ ] 12 Mistral (optional)

## Handoff notes
Newest first, five lines at most per step: what changed, decisions and why, what is not tested, anything surprising.

**Step 11, 30 December 2026**
- `README.md` is rewritten and checked against the code, `docs/RESULTS.md` explains its terms and puts better and worse side by side, and `docs/DEMO.md` is a two-minute demo to follow. `python -m replay_agent.load_steps` (new) loads the steps in `tests/data`, so a fresh clone can replay without a key.
- Proof: the README's commands were followed in a separate clone with its own containers and `runs`. The free part worked without a key, and the three paid commands cost $0.0057 together. 335 quick and 63 desktop tests passed there.
- Surprise: a renamed website button stops the run at once. The 10 second wait applies only to a screen that does not look as saved.
- Not tested: cloning from GitHub (a local clone was used), the desktop tests as one command (they ran split over four containers), the experiment from the clone, the demo at full length, Linux and Intel computers. On Linux the container may not be able to write to `runs/`.
- Before the repository becomes public: no key was found in any commit, but 33 commits show the owner's private email address. The owner still has to decide about that, check for employer names, and choose a licence.

**Step 10, 29 December 2026**
- `./scripts/run_experiment.sh 5 0.18 NAME.jsonl` does all runs in a container of its own and prints the table (`experiment.py`, `results.py`). 85 runs took 36 minutes and cost $0.104, and a trial $0.010. Results and limits are in `docs/RESULTS.md`; the raw log is in `results/` (not committed).
- No wrong entry in any run. Unchanged screen: script 5.2 seconds, combined 12.2, agent 55.1. Box really renamed: the script always stops. Combined entered 1 of 5 when only the safety check knew the approved name, and 5 of 5 when the model was told too. The agent entered 5 of 5 both times.
- Changed: a saved step gets no 0.5 second pause (replay 28 to 13 seconds), a person can approve a new box name (`approved_names` in `gnucash_bill.py`, used only by the experiment so far), and the fixed script writes a run record (`enter_bill script INV-203`). `enter_invoice` is gone.
- A separate review found no way for a wrong bill to pass, but faults in the counting, fixed before measuring: a saved bill counted as a safe stop, and a "next run" after a failed repair. The total is now waited for before posting.
- Not tested: a real rate limit, another invoice or model, the website in the comparison, another renamed control, Intel computers. `README.md` still says that nothing has been measured, which is for step 11.

**Step 9, 29 December 2026**
- `docker compose exec desktop python -m replay_agent.workflow INV-205` goes from the website to the saved bill in about 30 seconds with no model. `--learn` lets the model find its way on the website once, `--repair` works as in step 8, and `--renamed-button` really changes the website. Entering a bill without the website is now `python -m replay_agent.enter_bill agent|replay`, and replaces the commands in the notes below.
- The engine sees only the `Application` interface (`application.py`), and `tests/test_engine.py` fails if GnuCash or website code gets into it. The step store has a name per application, so steps saved before step 9 are not found.
- Decisions: a dispute is only noted in the run log (`outcome`). A website button may have any new name, so its effect is limited instead: only GET requests to three addresses get out, and scripts are off. The model never reads amounts. `invoice_page.py` reads what is visible, exactly or not at all.
- Two paid runs, $0.0006 together: learning took 5 calls, and repairing the renamed button took 3. The next run made none.
- Not tested: a redirect to another website, text hidden by colour or position, an invoice with other than two lines, Intel computers, and a repair in GnuCash during the whole workflow.

**Step 8, 29 December 2026**
- `docker compose exec desktop python -m replay_agent.replay INV-205 --repair` sends only a step that does not fit to the model (`repair.py`), within 10 calls and $0.02 per run. Without `--repair` nothing changed. With one saved box name changed, 4 of 4 real Haiku runs repaired it in 3 calls, about $0.0006 each, and the next replay made none.
- "Done" is decided by code: the saved screen must show, a value must really have been entered, and no key may have left the invoice line. `check_repair_action` blocks every other step. After verification only the new control name is saved, never the screens or pop-ups of that run, so a window that is gone or new for good costs a repair in every run.
- A separate review found two real faults before the commit, now fixed and tested: a pop-up seen once was saved and broke all later replays, and a repair that moved to the next invoice line saved a wrong bill with the right total.
- For step 10: the changed control was a changed saved step, not a changed screen. A name GnuCash itself changes is not on the safety list, so that run stops. The only real screen change tried is a tip that was already closed.
- Not tested: the real model on another kind of step, two repairs in one run on the real screen, and a repair in the second invoice line.

**Review of step 7, 29 December 2026**
- A separate review found no way for a wrong bill to be reported as a success, and one real gap in code shared by all approaches: an invoice in EUR was posted and saved as USD, and noticed only afterwards.
- `check_may_enter` now refuses any currency but USD, and lines with a negative amount, which stopped halfway because the typing program takes a minus sign for an option.
- A run that cannot read the screen or the book at the start is now logged too. The rate-limit seconds have a test.
- Known limit: a New Bill box that changes after it was read back, for example by someone typing in the viewer, is noticed only after saving.
- Not tested: GnuCash failing to open at all, which still ends without a log record.

**Step 7, 29 December 2026**
- `docker compose exec desktop python -m replay_agent.replay INV-205` enters a bill from `runs/steps.db` with zero model calls. `replay.py` compares the window titles and the status bar exactly before and after each step, waits up to 10 seconds, and stops without trying again. `entry_run.py` holds the checks and measuring shared with the agent.
- INV-205 is a new sample invoice. `tests/data/steps-from-inv-203.jsonl` holds the 30 steps of the real Haiku run, so the replay test needs no model and no `runs` folder.
- Every replay passed the verifier, in about 30 seconds: 21 for the actions, of which 15 are the fixed 0.5 second pause, and 9 for reading the screen. The fixed script takes about 5, so the pause is the first thing to look at before step 10.
- Surprise: one replay took 11 seconds longer than the others and still passed. The cause was not found, and it did not come back in 18 more replays.
- Not tested: another vendor or account (the book has one of each), other line counts, and a control that GnuCash itself renamed. A moved or extra control is noticed only if a step needs it, or if titles or the status bar change.

**Step 6, 29 December 2026**
- After a verified run, `keep_steps` in `agent.py` saves its steps in `runs/steps.db` (not committed). `steps.py` makes the placeholders and fills them in, `step_store.py` is the database. One real Haiku run on INV-203 saved 30 steps for $0.0046.
- Beyond the brief: nothing is saved either if a field was never filled in, because GnuCash's default may be wrong for the next invoice. Newer steps replace older ones only for the same number of lines.
- Surprise: the status bar repeats each typed value, so it is matched against a strict list: known column texts, the date in words, or the value just typed.
- For step 7: the first step closes "Tip of the Day", so a replay needs that pop-up. Two lines with the same description make GnuCash fill in the rest by itself, which the saved screens will not match.
- Not tested: replaying any step, a real run with other invoices or line counts, and a real run in which an action failed. Reading the screen adds about 0.1 seconds per action to the "agent only" time.

**Step 5, 28 December 2026**
- `docker compose exec desktop python -m replay_agent.agent INV-203` enters a bill with Claude Haiku 5.5 and adds a record with every action to `runs/runs.jsonl` (not committed). It costs real money, about $0.004 and 50 seconds per run.
- `planner.py` talks to the model, `safety.py` allows or blocks each action in code, `gnucash_screen.py` carries it out, `agent.py` is the loop. Limits: 60 model calls and $0.10 per run. `entry_checks.py` is shared with the fixed script.
- The first real run gave up safely: Haiku skipped a grid column and had no key to go back. After adding shift+Tab and the column order to the instructions, 4 of 4 runs passed the verifier. After the review fixes below, 3 of 3 new runs passed too. All real runs together cost $0.036.
- `tests/test_gnucash_screen.py` runs the full loop on the real screen with prepared actions, for free.
- Not tested: a real rate limit, other invoices, changed screens. Only Haiku has a price, so another model needs one in `planner.py`. There is no time limit for a whole run, only for calls and cost. The agent cannot correct a grid cell or a confirmed New Bill window, so it must give up. A forgotten date in the New Bill window is caught only after saving, by the verifier.
- A separate review found gaps, now fixed and tested: keys work only while the bill is the only open window, each box accepts only its own invoice value, one bill per run, an extra transaction or account in the book fails the run, and an unexpected error still leaves a record.

**Step 4, 28 December 2026**
- `enter_invoice` in `src/replay_agent/fixed_script.py` refuses disputed, repeated or half-entered bills, then enters, posts, saves and verifies. It passed 5 out of 5 from fresh books, about 5 seconds each.
- `is_bill_in_book` and `count_bills` are new in the verifier. Counting before and after shows a stray bill with a wrong number and shipment.
- Surprise: Post Bill must be opened with the mouse (`choose_menu_item`), or the adapter can see no windows. See SPEC.
- After a failure the half-entered bill stays on the screen for a person, and the next run refuses to start.
- Not tested: other invoices that are allowed, the wrong posting account, a stray bill in a full run, and the automatic save question appearing during a run.

**Step 3, 28 December 2026**
- `src/replay_agent/desktop.py` clicks by name, fills and reads boxes beside labels, picks suggestions and waits for the status bar. It raises `DesktopError` unless exactly one control matches and the text reads back the same.
- `open-fresh-book` in the container restarts GnuCash on a fresh book. The image now has the locked Python packages, so rebuild it with `docker compose up --build --detach` after changing `pyproject.toml` or `docker/`.
- Surprise: the date box is invisible and dates can change without an error (see SPEC). The vendor is typed without its last letter, so the full name can only come from a picked suggestion.
- A filled bill was saved once by hand-run script, and the verifier found only the lines and posting missing.
- Not tested: entering lines, posting, two vendors with similar names, other screen sizes. `fill_hidden_box` uses the mouse, so do not move it in the viewer during a run.

**Step 2, 28 December 2026**
- `find_dispute_reasons` (rules) and `find_bill_problems` (verifier) return a list of reasons in plain words. An empty list means allowed or verified. The rules also block lines that do not add up, lines with part of a cent, and totals of zero or less.
- `tests/data/inv-203-posted.gnucash` was made by GnuCash's own Python library (`scripts/make_posted_book.py`). The log of the bill posted by hand in step 0 shows the same posted amounts.
- A separate review found that a second bill with a mistyped number passed. A bill now counts as a duplicate if its number or its shipment matches, so two real invoices for one shipment would stop the run.
- The container has no Pydantic, so run desktop tests by file name there. Step 3 must install the package in the image if the adapter needs it.
- Not tested: a posted bill saved from the real screen (step 4 will). The posting date must equal the invoice date, so step 4 must always set it. Not caught: a stray bill with both its number and shipment mistyped (needs a before and after comparison of the book).

**Step 1, 27 December 2026**
- GnuCash 5.5 runs in an ARM Ubuntu 24.04 container. Start: `docker compose up --build --detach`. Watch: http://localhost:6080/vnc.html. Test: `docker compose exec desktop pytest tests/test_desktop.py`.
- `samples/` is mounted read-only and copied to `~/book` on every start, because step 0 had overwritten `samples/test-books.gnucash` with an empty book. It was restored from GnuCash's own backup.
- Surprise: while GnuCash opens, controls can vanish mid-read and raise `GLib.GError`. The test reads again until a deadline. The step 3 adapter will need the same care.
- `New Bill…` is found without opening its menu, even with "Tip of the Day" showing. That pop-up appears on every fresh container, and closing GnuCash stops the container.
- Not tested: clicking, typing, saving, and Intel computers.
