# Progress

**Next step:** 3

## Done
- [x] 0 By hand
- [x] 1 Virtual desktop
- [x] 2 Rules and verifier
- [ ] 3 Desktop adapter
- [ ] 4 Fixed script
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
