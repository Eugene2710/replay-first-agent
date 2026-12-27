# Progress

**Next step:** 2

## Done
- [x] 0 By hand
- [x] 1 Virtual desktop
- [ ] 2 Rules and verifier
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

**Step 1, 27 December 2026**
- GnuCash 5.5 runs in an ARM Ubuntu 24.04 container. Start: `docker compose up --build --detach`. Watch: http://localhost:6080/vnc.html. Test: `docker compose exec desktop pytest -m desktop`.
- `samples/` is mounted read-only and copied to `~/book` on every start, because step 0 had overwritten `samples/test-books.gnucash` with an empty book. It was restored from GnuCash's own backup.
- Surprise: while GnuCash opens, controls can vanish mid-read and raise `GLib.GError`. The test reads again until a deadline. The step 3 adapter will need the same care.
- `New Bill…` is found without opening its menu, even with "Tip of the Day" showing. That pop-up appears on every fresh container, and closing GnuCash stops the container.
- Not tested: clicking, typing, saving, and Intel computers.
