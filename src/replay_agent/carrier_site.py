"""A small pretend carrier website: search for an invoice, open it, read it. All data is made up.

Look at it on your own computer: python -m replay_agent.carrier_site
"""

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from replay_agent.invoice import Invoice, load_invoices

SITE_NAME: str = "Example Harbour Freight"


@dataclass(frozen=True)
class SiteText:
    """Names on the website that can be changed, to see what happens to the saved steps."""

    search_button: str = "Search"
    total_label: str = "Total charged"


def render_page(address: str, invoices: list[Invoice], text: SiteText) -> tuple[int, str]:
    """Return the status and the page for an address."""
    parts = urlsplit(address)
    by_number: dict[str, Invoice] = {invoice.invoice_number: invoice for invoice in invoices}
    if parts.path == "/":
        return 200, _start_page(text)
    if parts.path == "/search":
        number: str = parse_qs(parts.query).get("number", [""])[0]
        return 200, _results_page(number, by_number.get(number))
    invoice: Invoice | None = by_number.get(parts.path.removeprefix("/invoices/"))
    if parts.path.startswith("/invoices/") and invoice is not None:
        return 200, _invoice_page(invoice, text)
    return 404, _page("Page not found", "<p>There is no such page.</p>")


def _start_page(text: SiteText) -> str:
    """Return the page with the search box."""
    return _page(
        "Find an invoice",
        '<form action="/search"><label for="number">Invoice number</label> '
        '<input type="text" id="number" name="number"> '
        f"<button>{escape(text.search_button)}</button></form>",
    )


def _results_page(number: str, invoice: Invoice | None) -> str:
    """Return the page with a link to the invoice, if there is one with exactly this number."""
    if invoice is None:
        return _page(f"Results for {number}", "<p>No invoice found.</p>")
    found: str = escape(invoice.invoice_number)
    return _page(f"Results for {number}", f'<ul><li><a href="/invoices/{found}">{found}</a></ul>')


def _invoice_page(invoice: Invoice, text: SiteText) -> str:
    """Return the page of one invoice."""
    # Only what a carrier knows. The agreed price and the expense account are ours.
    details: list[tuple[str, str]] = [
        ("Invoice number", invoice.invoice_number),
        ("Carrier", invoice.vendor),
        ("Shipment number", invoice.shipment_number),
        ("Invoice date", invoice.invoice_date.isoformat()),
        ("Currency", invoice.currency),
        (text.total_label, f"{invoice.total_charged:.2f}"),
    ]
    detail_rows: str = "".join(
        f"<tr><th>{escape(name)}</th><td>{escape(value)}</td></tr>" for name, value in details
    )
    charge_rows: str = "".join(
        f"<tr><td>{escape(line.description)}</td><td>{line.quantity}</td>"
        f"<td>{line.unit_price:.2f}</td><td>{line.quantity * line.unit_price:.2f}</td></tr>"
        for line in invoice.lines
    )
    return _page(
        f"Invoice {invoice.invoice_number}",
        f"<table><caption>Invoice details</caption>{detail_rows}</table>"
        "<table><caption>Charges</caption><tr><th>Description</th><th>Quantity</th>"
        f"<th>Unit price</th><th>Amount</th></tr>{charge_rows}</table>",
    )


def _page(title: str, content: str) -> str:
    """Put the content in a whole page. The title tells a program which page this is."""
    full_title: str = escape(f"{title} - {SITE_NAME}")
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{full_title}</title>'
        "<style>body{font-family:sans-serif;margin:2rem}td,th{padding:.3rem 1rem;text-align:left}"
        "table{margin-bottom:2rem}</style></head>"
        f'<body><a href="/">Home</a><h1>{escape(title)}</h1>{content}</body></html>'
    )


@contextmanager
def serve_site(answer: Callable[[str], tuple[int, str]], port: int = 0) -> Iterator[str]:
    """Serve pages to this computer only, and return the address. Port 0 means any free one."""

    class Handler(BaseHTTPRequestHandler):
        """Answers GET requests. The library refuses every other kind by itself."""

        def do_GET(self) -> None:
            """Send one page."""
            status, page = answer(self.path)
            body: bytes = page.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Print nothing, because the output belongs to the run."""

    server: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread: Thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def main() -> None:
    """Serve the sample invoices until Return is pressed."""
    invoices: list[Invoice] = load_invoices(Path("samples/invoices.json"))

    def answer(address: str) -> tuple[int, str]:
        return render_page(address, invoices, SiteText())

    with serve_site(answer, port=8000) as site_url:
        print(f"Open {site_url} in a browser. Press Return here to stop.")
        sys.stdin.readline()


if __name__ == "__main__":
    main()
