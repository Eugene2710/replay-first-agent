# Progress

**Next step:** 5

## Done
- [x] 0 By hand
- [x] 1 Virtual desktop
- [x] 2 Rules and verifier
- [x] 3 Desktop adapter
- [x] 4 Fixed script
- [ ] 5 Agent loop
- [ ] 6 Save steps
- [ ] 7 Replay
- [ ] 8 Repair
- [ ] 9 Browser
- [ ] 10 Experiment
- [ ] 11 Write-up
- [ ] 12 Mistral (optional)

## Handoff notes
Newest first, five lines at most per step: what changed, decisions and why, what is not tested, anything surprising.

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
