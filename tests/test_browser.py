"""Operate the pretend carrier website with a real browser, also when its pages are changed.

Run inside the container: docker compose exec desktop pytest tests/test_browser.py
"""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.browser import CarrierBrowser, open_browser
from replay_agent.carrier_rules import CarrierWebsite
from replay_agent.carrier_site import SiteText, render_page, serve_site
from replay_agent.invoice import AgreedPrice, Invoice, load_agreed_prices, load_invoices
from replay_agent.invoice_page import PageError, read_invoice
from replay_agent.planner import ToolCall
from replay_agent.tools import ToolError

pytestmark = pytest.mark.desktop

INVOICES: list[Invoice] = load_invoices(Path("samples/invoices.json"))
AGREED: dict[str, AgreedPrice] = load_agreed_prices(Path("samples/agreed_prices.json"))
Change = Callable[[str], str]


def site_with(change: Change, asked: list[str] | None = None) -> Callable[[str], tuple[int, str]]:
    """Return the website with every page changed, noting which addresses were asked for."""

    def answer(address: str) -> tuple[int, str]:
        if asked is not None:
            asked.append(address)
        status, page = render_page(address, INVOICES, SiteText())
        return status, change(page)

    return answer


def unchanged(page: str) -> str:
    """Return the page as it is."""
    return page


def act(browser: CarrierBrowser, name: str, **arguments: str) -> str:
    """Do one action, with the same check as in a real run."""
    call: ToolCall = ToolCall("1", name, arguments)
    CarrierWebsite("INV-203", browser).check_action(call)
    return browser.run(call)


def open_invoice(browser: CarrierBrowser, number: str) -> None:
    """Go from the start page to the page of an invoice."""
    browser.run(ToolCall("1", "fill_box", {"label": "Invoice number", "text": number}))
    browser.run(ToolCall("1", "click", {"control": "Search"}))
    browser.run(ToolCall("1", "click", {"control": number}))


@pytest.mark.parametrize("invoice", INVOICES, ids=[item.invoice_number for item in INVOICES])
def test_every_invoice_is_read_exactly(invoice: Invoice) -> None:
    """Compared with the sample file, because the verifier compares only with what was read."""
    number: str = invoice.invoice_number
    with serve_site(site_with(unchanged)) as site_url, open_browser(site_url, number) as browser:
        open_invoice(browser, number)
        assert browser.read_state().windows == [f"Invoice {number} - {invoice.vendor}"]
        assert read_invoice(browser.read_page(), number, AGREED) == invoice


def test_look_shows_a_model_what_it_can_use() -> None:
    """The names in the answer are the names that the actions need."""
    with serve_site(site_with(unchanged)) as site_url, open_browser(site_url, "INV-203") as browser:
        seen: str = act(browser, "look")
    assert "Find an invoice" in seen
    assert 'textbox "Invoice number"' in seen
    assert 'button "Search"' in seen


def rename_total(page: str) -> str:
    """Give the total another name."""
    return page.replace("Total charged", "Amount due")


def hide_total(page: str) -> str:
    """Hide the total and show another one. A person would see only the second."""
    return page.replace(
        "<tr><th>Total charged</th><td>450.00</td></tr>",
        "<tr style='display:none'><th>Total charged</th><td>450.00</td></tr>"
        "<tr><th>Total charged</th><td>999.00</td></tr>",
    )


def hide_field(page: str) -> str:
    """Hide the currency, so that a person would not see it either."""
    return page.replace("<td>USD</td>", "<td style='display:none'>USD</td>")


def add_table(page: str) -> str:
    """Add a table that nobody has seen before."""
    return page.replace(
        "</body>", "<table><caption>Credits</caption><tr><td>5.00</td></tr></table></body>"
    )


@pytest.mark.parametrize("change", [rename_total, hide_field, add_table])
def test_changed_invoice_page_is_not_read(change: Change) -> None:
    """Stopping is better than an invoice with a guess in it."""
    with serve_site(site_with(change)) as site_url, open_browser(site_url, "INV-203") as browser:
        open_invoice(browser, "INV-203")
        with pytest.raises(PageError):
            read_invoice(browser.read_page(), "INV-203", AGREED)


def test_only_what_a_person_sees_is_read() -> None:
    """The hidden total is the agreed one, so reading it would hide the wrong charge."""
    with serve_site(site_with(hide_total)) as site_url:
        with open_browser(site_url, "INV-203") as browser:
            open_invoice(browser, "INV-203")
            invoice: Invoice = read_invoice(browser.read_page(), "INV-203", AGREED)
    assert invoice.total_charged == Decimal("999.00")


def add_pay_button(page: str) -> str:
    """Add a button that sends data."""
    return page.replace(
        "</body>", "<form method='post' action='/pay'><button>Pay now</button></form></body>"
    )


def add_pay_link(page: str) -> str:
    """Add a link that changes something although it only opens a page."""
    return page.replace("</body>", "<a href='/invoices/INV-203/pay'>Pay now</a></body>")


def add_other_invoice(page: str) -> str:
    """Add a link to another invoice."""
    return page.replace("</body>", "<a href='/invoices/INV-205'>Pay now</a></body>")


@pytest.mark.parametrize("change", [add_pay_button, add_pay_link, add_other_invoice])
def test_forbidden_request_never_reaches_the_website(change: Change) -> None:
    """The name is not on any list, so only the request itself can be refused."""
    asked: list[str] = []
    with serve_site(site_with(change, asked)) as site_url:
        with open_browser(site_url, "INV-203") as browser:
            with pytest.raises(ToolError, match="blocked"):
                act(browser, "click", control="Pay now")
            # The page is still there, so a model could go on with the right control.
            assert browser.read_state().windows == ["Find an invoice - Example Harbour Freight"]
    assert asked == ["/"]


def test_script_on_the_page_does_not_run() -> None:
    """A script could send something without any click."""

    def add_script(page: str) -> str:
        return page.replace("</body>", "<script>document.title = 'changed'</script></body>")

    with serve_site(site_with(add_script)) as site_url:
        with open_browser(site_url, "INV-203") as browser:
            assert browser.read_state().windows == ["Find an invoice - Example Harbour Freight"]


def add_second_button(page: str) -> str:
    """Add another button with the same name."""
    return page.replace("</body>", "<button>Search</button></body>")


def test_control_must_exist_exactly_once() -> None:
    """Choosing one of two would be a guess, and so would a part of a name."""
    with serve_site(site_with(add_second_button)) as site_url:
        with open_browser(site_url, "INV-203") as browser:
            with pytest.raises(ToolError, match="found 2"):
                act(browser, "click", control="Search")
            with pytest.raises(ToolError, match="found 0"):
                act(browser, "click", control="Sear")
            with pytest.raises(ToolError, match="found 0"):
                act(browser, "fill_box", label="Reference", text="INV-203")


def test_website_that_is_down_is_reported() -> None:
    """The run stops with a reason instead of a long error from the browser."""
    with serve_site(site_with(unchanged)) as site_url:
        pass
    with pytest.raises(ToolError, match="does not answer"):
        with open_browser(site_url, "INV-203"):
            pass
