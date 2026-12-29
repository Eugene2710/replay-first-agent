# Specification

## What we are testing
When a system has no API or file import, companies choose between scripts that break and agents that are slow. Can combining them give the speed of a script without wrong entries when the screen changes?

## Workflow
1. Read a carrier invoice from a small website we build ourselves.
2. Compare the charge with the agreed price in ordinary code.
3. Equal to the cent: enter the bill in GnuCash and post it.
4. Not equal: mark it disputed in the run log and stop. Nothing is entered in GnuCash, and the website is only read. A person decides what to tell the carrier.
5. Read the saved GnuCash file and compare it with the invoice.

## Must be true when finished
- INV-203 is entered once, posted, and every saved field matches the invoice.
- INV-204 is never entered.
- A repeat run on an unchanged screen makes **zero** model calls.
- When one step no longer matches, only that step goes to the model.
- A step is saved only after the saved record has been verified.
- Running the same invoice twice does not create a second bill.
- When unsure, the run stops with a clear reason. It never guesses.
- Every run logs: approach, screen, success, seconds, seconds spent waiting for rate limits, model calls, tokens, cost and wrong entries.

## Parts
| Part | Job |
|---|---|
| Engine | Decides between replaying a saved step and asking the model. Knows no application, only the `Application` interface |
| Step store | Verified steps in SQLite, with placeholders such as `{invoice_number}` |
| Desktop adapter | Finds and operates GnuCash controls through AT-SPI, the Linux accessibility interface |
| Browser adapter | Operates the carrier website through Playwright, and lets only the needed requests out |
| Page reader | Turns the invoice page into an invoice, exactly or not at all. The agreed price and the account come from `samples/agreed_prices.json` |
| Planner | Small interface around a language model. Claude Haiku 5.5 first, Mistral later. `AGENT_MODEL` in `.env` names the model |
| Safety check | Code that allows or blocks each action. Not a prompt |
| Verifier | Reads the saved file. Never trusts the screen |
| Approved names | New names of boxes that a person has checked. Without one, a box with an unknown name is never filled |
| Experiment | Runs the three approaches on changed screens, and makes the table in `docs/RESULTS.md` from the run log |

Saved step. The `intent` tells the model what the step is for when it has to be repaired:

```json
{
  "intent": "Enter the shipment number: {shipment_number}",
  "action": "fill_box",
  "arguments": {"window": "New Bill", "label": "Billing ID", "text": "{shipment_number}"},
  "expect_before": {"windows": ["*test-books.gnucash - Accounts - GnuCash", "New Bill - {invoice_number}"], "status_bar": ""},
  "expect_after": {"windows": ["*test-books.gnucash - Accounts - GnuCash", "New Bill - {invoice_number}"], "status_bar": ""}
}
```

## Facts observed in GnuCash
Tested on 26 December 2026 with GnuCash 5.5 on Ubuntu 24.04, on a virtual screen. Re-check them if the version changes.

**Finding controls**
- Buttons and menu items have names and can be clicked by name.
- Some names end in the single character `…`, not three dots: `New Bill…` is correct, `New Bill...` finds nothing.
- Text boxes have **no name**, and their labels are **not linked** to them. Find a box by its position beside the label.
- The New Bill window has two buttons named `Select…`, so a name alone can be ambiguous.
- The **date box is invisible** to the accessibility interface, although its label is not. Click beside the label, and read the box back by copying it.
- The window title changes from `New Bill` to `New Bill - INV-203` as the number is typed.

- The label of a box in the New Bill window comes from `/usr/share/gnucash/gtkbuilder/dialog-invoice.glade`. Changing it there really renames the box when GnuCash is opened again (29 December 2026).
- "Tip of the Day" does not block the main window: the fixed script enters a bill with it open.

**The form moves**
- After a vendor is chosen, the Job row grows and pushes everything below it down by 17 pixels.
- A click at the old Billing ID position then landed in Vendor. The shipment number was lost **with no error**. Always look the control up again just before using it, and read the box back after typing.

**Dates can change without an error**
- With the default date format, typing `12/22/2026` left `12/22/20`. The container therefore uses GnuCash's year-month-day format.
- An impossible date such as `2026-13-45` is replaced with another date, with no message.

**The line-item grid cannot be read**
- The grid shows no cells to the accessibility interface, so no cell can be found by name.
- It works by keyboard. From Description, Tab moves to Action, Expense Account, Quantity, Unit Price, then a new line.
- The status bar at the bottom is readable and describes the current column. Check it before typing:

| Column | Status bar text |
|---|---|
| Description | `Enter the Entry Description` |
| Action | `Enter the type of Entry` |
| Expense Account | `Enter the income/expense account for the Entry, or choose one from the list` |
| Quantity | `Enter the Quantity of units for this Entry` |
| Unit Price | `Enter the unit-Price for this Entry` |

- After a value is typed, the status bar shows that value instead of the column text.
- Return or Tab after the Unit Price finishes the line. The status bar then shows the bill's date in words, such as `Saturday 05 December 2026`.
- Leaving a half-typed line, with Return or by pressing Tab past Unit Price, keeps it as its own line. The next line shows the same column texts, so the values end up on two lines while the total is still right.
- When a description repeats an earlier line, GnuCash fills in the rest of the line by itself, and the status bar shows values such as `1.00`.

**Pop-ups seen**
- "Tip of the Day" on opening. Its button is `Close`.
- If GnuCash was killed earlier, "could not obtain the lock". `Open Anyway` is safe only for our own test copy.
- Posting asks "Do you really want to post the invoice?" with dates and an account. The dates start as the bill's own date.
- After about five minutes with unsaved changes, GnuCash asks "Save file automatically?". That window is also titled `Question`.
- While a question opened through the accessibility interface is on the screen, that connection sees no windows. Open Post Bill with real mouse clicks instead.

**Saving**
- GnuCash accepts the same bill number twice, with no warning.
- A bill is posted in the book's own currency, whatever the invoice says. Other currencies are refused before entry.
- A `*` at the start of the window title means there are unsaved changes.
- Post Bill is in the Edit menu. Posting does not save the file: press Save afterwards.
- `samples/check_bill.py` reads a saved bill without opening GnuCash.

## Facts observed in the browser
Tested on 29 December 2026 with Playwright 1.66.1 and its Chromium without a window, on Ubuntu 24.04 (ARM).
- Playwright's installer needs the package `libatomic1`, which the Ubuntu image does not have.
- A click returns before the next page is there. Wait for the new page, or the old title is read.
- Stopping a request with the reason `aborted` leaves the old page open, so a run can go on from there.
- With scripts switched off, Playwright can still find, fill and click controls.
- Hidden rows and cells are part of the page's code. Only visible ones may be read, or a hidden total could replace the one a person sees.

## Not tested yet
- GnuCash inside a Docker container on an Intel computer (Apple silicon works)
- Whether changing the language changes the control names (a possible changed-screen test)

## Out of scope
Scanned invoices, real data, payments, many tasks at once, user accounts, a web dashboard.
