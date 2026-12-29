"""Check what the pretend carrier website shows, and above all what it does not show."""

from pathlib import Path
from urllib.request import urlopen

import pytest

from replay_agent.carrier_site import SiteText, render_page, serve_site
from replay_agent.invoice import Invoice, load_invoices

INVOICES: list[Invoice] = load_invoices(Path(__file__).parent.parent / "samples" / "invoices.json")
DISPUTED: Invoice = INVOICES[1]
UNCHANGED: SiteText = SiteText()


def render(address: str, text: SiteText = UNCHANGED) -> str:
    """Return the page at this address."""
    status, page = render_page(address, INVOICES, text)
    assert status == 200
    return page


@pytest.mark.parametrize("address", ["/", "/search?number=INV-204", "/invoices/INV-204"])
def test_our_own_records_are_never_shown(address: str) -> None:
    """A carrier does not know our agreed price or our expense account."""
    # INV-204 is the one whose charge differs, so its agreed price would stand out on the page.
    page: str = render(address)
    assert str(DISPUTED.agreed_price) not in page
    assert "Expenses" not in page
    assert "greed" not in page


def test_invoice_page_shows_what_was_charged() -> None:
    """Everything else that is needed to enter the bill."""
    page: str = render("/invoices/INV-204")
    for shown in ("INV-204", DISPUTED.vendor, "SHP-1002", "2026-12-22", "USD", "482.50", "102.50"):
        assert shown in page


def test_search_finds_only_the_exact_number() -> None:
    """INV-20 is a part of every number, and must not lead to any of them."""
    assert "/invoices/INV-203" in render("/search?number=INV-203")
    assert "/invoices/" not in render("/search?number=INV-20")


def test_text_from_a_visitor_is_shown_as_text() -> None:
    """A search term must not become part of the page's code."""
    assert "<script>" not in render("/search?number=%3Cscript%3E")


def test_unknown_address_is_an_error() -> None:
    """A page that does not exist must not look like an invoice."""
    assert render_page("/invoices/INV-999", INVOICES, SiteText())[0] == 404
    assert render_page("/pay", INVOICES, SiteText())[0] == 404


def test_changed_names_are_really_on_the_page() -> None:
    """The changed website differs, and not only our idea of it."""
    changed: SiteText = SiteText(search_button="Find invoice", total_label="Amount due")
    assert "Find invoice" in render("/", changed)
    assert ">Search<" not in render("/", changed)
    assert "Amount due" in render("/invoices/INV-203", changed)


def test_site_answers_over_the_network() -> None:
    """The browser gets the same page as the tests above."""

    def answer(address: str) -> tuple[int, str]:
        return render_page(address, INVOICES, SiteText())

    with serve_site(answer) as site_url, urlopen(site_url + "/invoices/INV-203") as response:
        assert response.read().decode() == render("/invoices/INV-203")
