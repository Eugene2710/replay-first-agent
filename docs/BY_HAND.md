# Step 0: enter one bill by hand

A carrier (the vendor) has sent an invoice. Recording it in the accounting software as money owed is called entering a vendor bill. Everything here is made up.

| | INV-203 | INV-204 |
|---|---|---|
| Vendor | Example Harbour Freight | Example Harbour Freight |
| Shipment number | SHP-1001 | SHP-1002 |
| Invoice date | 22 December 2026 | 22 December 2026 |
| Base freight, Singapore to Port Klang | $380.00 | $380.00 |
| Fuel surcharge | $70.00 | $102.50 |
| **Total charged** | **$450.00** | **$482.50** |
| Agreed price | $450.00 | $450.00 |
| **What to do** | Enter it | Do not enter it. It is $32.50 too high |

## Steps
1. Install GnuCash from gnucash.org. Copy `samples/test-books.gnucash` to your Desktop and open the copy. It already has the accounts and the vendor.
2. Close "Tip of the Day" if it appears.
3. Choose **Business > Vendor > New Bill…**
4. Fill in the window, then press **OK**:
   - Bill ID: `INV-203`
   - Date Opened: 22 December 2026 (your Mac may show the day before the month)
   - Vendor: type `Example` and pick **Example Harbour Freight**
   - Billing ID: `SHP-1001`
5. In the grid, click **Description** and use Tab to move between columns:

   | Description | Action | Expense Account | Quantity | Unit Price |
   |---|---|---|---|---|
   | Base freight, Singapore to Port Klang | leave empty | Expenses:Freight | 1 | 380.00 |
   | Fuel surcharge | leave empty | Expenses:Freight | 1 | 70.00 |

6. Check that the bottom of the window says **Total: $450.00**.
7. Choose **Edit > Post Bill**. Check the account is Liabilities:Accounts Payable, then press **OK**.
8. Press **Save**.
9. From the project folder, check the saved file:

   ```bash
   uv run python samples/check_bill.py ~/Desktop/test-books.gnucash INV-203
   ```

It should look like `docs/finished-bill.png`.

## Notice while you do it
- What moves on the form when you pick the vendor?
- What does the bar at the bottom say as you press Tab?
- Which moments would a script get wrong if a pop-up appeared?
- What tells you the bill was really saved?

These steps were tested on GnuCash 5.5 for Linux. The Mac version may look slightly different.
