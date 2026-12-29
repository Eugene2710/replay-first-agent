"""The whole workflow: read an invoice on the website, check its price and enter it in GnuCash.

Run inside the container:
python -m replay_agent.workflow INV-205            saved steps, no model at all
python -m replay_agent.workflow INV-203 --learn    the model finds its way on the website once
python -m replay_agent.workflow INV-205 --repair   a step that does not fit goes to the model
Add --renamed-button to give the website's search button another name.
The bill in GnuCash always needs saved steps. See enter_bill.py for how the model makes them.
"""

import argparse
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from replay_agent import carrier_rules, gnucash_tools
from replay_agent.agent import Limits, keep_steps, run_loop
from replay_agent.application import FINISHED
from replay_agent.carrier_rules import Browser, CarrierWebsite
from replay_agent.carrier_site import SiteText, render_page, serve_site
from replay_agent.enter_bill import (
    BOOK_PATH,
    STORE_PATH,
    open_fresh_book,
    read_model_settings,
    report,
    start_record,
)
from replay_agent.entry_checks import DisputeError, check_price
from replay_agent.entry_run import run_entry
from replay_agent.gnucash_bill import GnuCashBill, Screen
from replay_agent.invoice import AgreedPrice, Invoice, load_agreed_prices, load_invoices
from replay_agent.invoice_page import PageError, read_invoice
from replay_agent.planner import StartPlanner, make_start_planner
from replay_agent.repair import keep_repairs
from replay_agent.replay import WAIT_SECONDS, replay_steps
from replay_agent.run_log import RunRecord

# Three pages need about five calls.
LEARN_LIMITS: Limits = Limits(model_calls=15, cost_dollars=Decimal("0.01"))


@dataclass(frozen=True)
class ModelHelp:
    """Where the model may help. None means that the run stops there instead."""

    learn_website: StartPlanner | None = None
    repair_website: StartPlanner | None = None
    repair_bill: StartPlanner | None = None


def run_workflow(
    invoice_number: str,
    open_browser: Callable[[], AbstractContextManager[Browser]],
    agreed_prices: dict[str, AgreedPrice],
    open_gnucash: Callable[[], Screen],
    book_path: Path,
    store_path: Path,
    model_help: ModelHelp,
    wait_seconds: float = WAIT_SECONDS,
) -> tuple[RunRecord, list[str]]:
    """Do the whole workflow. Return one record, and in words what was saved for the next run."""
    record: RunRecord = start_record(
        "replay" if model_help == ModelHelp() else "combined", invoice_number
    )
    start: float = time.monotonic()
    try:
        with open_browser() as browser:
            website: CarrierWebsite = CarrierWebsite(invoice_number, browser)
            reason: str = _open_invoice(website, store_path, record, model_help, wait_seconds)
            if reason != FINISHED:
                record.stop_reason = f"website: {reason}"
                return record, []
            invoice: Invoice = read_invoice(browser.read_page(), invoice_number, agreed_prices)
        check_price(invoice)
    except PageError as error:
        record.stop_reason = f"the invoice page is not as expected: {error}"
        return record, []
    except DisputeError as error:
        # Before GnuCash is even opened. A person decides what to tell the carrier.
        record.outcome = "disputed"
        record.stop_reason = f"refused: {error}"
        return record, []
    except Exception as error:
        # Whatever went wrong, the calls made so far were paid for.
        record.stop_reason = f"stopped on the website: {type(error).__name__}: {error}"
        return record, []
    finally:
        record.seconds = time.monotonic() - start

    try:
        screen: Screen = open_gnucash()
    except Exception as error:
        record.stop_reason = f"GnuCash could not be opened: {type(error).__name__}: {error}"
        return record, []
    bill: GnuCashBill = GnuCashBill(invoice, screen)

    def enter() -> str:
        return replay_steps(bill, store_path, record, wait_seconds, model_help.repair_bill)

    run_entry(record, invoice, book_path, screen, enter)
    # Only now, because a verified bill is the only proof that the website was used rightly.
    if not record.success or not record.model_calls:
        return record, []
    if model_help.learn_website is not None:
        return record, [keep_steps(website, record, store_path)]
    return record, [keep_repairs(name, record, store_path) for name in (website.name, bill.name)]


def _open_invoice(
    website: CarrierWebsite,
    store_path: Path,
    record: RunRecord,
    model_help: ModelHelp,
    wait_seconds: float,
) -> str:
    """Go to the page of the invoice, and return why it stopped."""
    if model_help.learn_website is None:
        return replay_steps(website, store_path, record, wait_seconds, model_help.repair_website)
    task: str = carrier_rules.describe_task(record.invoice_number)
    planner = model_help.learn_website(task)
    return run_loop(planner, website, LEARN_LIMITS, record, website.check_action)


def make_model_help(is_learning: bool) -> ModelHelp:
    """Return the ways to start the real model."""
    api_key, model = read_model_settings()
    if is_learning:
        return ModelHelp(
            learn_website=make_start_planner(
                api_key, model, carrier_rules.INSTRUCTIONS, carrier_rules.TOOL_DEFINITIONS
            )
        )
    return ModelHelp(
        repair_website=make_start_planner(
            api_key, model, carrier_rules.REPAIR_INSTRUCTIONS, carrier_rules.REPAIR_TOOL_DEFINITIONS
        ),
        repair_bill=make_start_planner(
            api_key, model, gnucash_tools.REPAIR_INSTRUCTIONS, gnucash_tools.REPAIR_TOOL_DEFINITIONS
        ),
    )


def main() -> int:
    """Run the workflow for one sample invoice, with our own website and a fresh book."""
    # Imported here because the browser is installed only in the container.
    from replay_agent.browser import CarrierBrowser, open_browser

    parser: argparse.ArgumentParser = argparse.ArgumentParser()
    parser.add_argument("invoice_number")
    help_options = parser.add_mutually_exclusive_group()
    help_options.add_argument("--learn", action="store_true", help="costs money")
    help_options.add_argument("--repair", action="store_true", help="may cost money")
    parser.add_argument("--renamed-button", action="store_true", help="change the website")
    options: argparse.Namespace = parser.parse_args()

    model_help: ModelHelp = ModelHelp()
    if options.learn or options.repair:
        model_help = make_model_help(options.learn)
    invoices: list[Invoice] = load_invoices(Path("samples/invoices.json"))
    button: str = "Find invoice" if options.renamed_button else "Search"
    text: SiteText = SiteText(search_button=button)

    def answer(address: str) -> tuple[int, str]:
        return render_page(address, invoices, text)

    with serve_site(answer) as site_url:

        def open_site() -> AbstractContextManager[CarrierBrowser]:
            return open_browser(site_url, options.invoice_number)

        record, messages = run_workflow(
            options.invoice_number,
            open_site,
            load_agreed_prices(Path("samples/agreed_prices.json")),
            open_fresh_book,
            BOOK_PATH,
            STORE_PATH,
            model_help,
        )
    report(record)
    print("\n".join(messages))
    return 0 if record.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
