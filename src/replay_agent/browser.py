"""Operate the carrier website with Playwright. Works only where its browser is installed.

The same rules as for GnuCash: use a control only if exactly one has this name, and read a box
back after typing. Anything else raises ToolError.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager

from playwright.sync_api import Browser as PlaywrightBrowser
from playwright.sync_api import BrowserContext, Frame, Locator, Page, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from replay_agent.carrier_rules import is_allowed_request
from replay_agent.invoice_page import PageText
from replay_agent.planner import ToolCall
from replay_agent.steps import ScreenState
from replay_agent.tools import ToolError

TIMEOUT_SECONDS: float = 5
POLL_MILLISECONDS: float = 20


@contextmanager
def open_browser(site_url: str, invoice_number: str) -> Iterator["CarrierBrowser"]:
    """Open the start page of the website in a new browser, which may only read this invoice."""
    with sync_playwright() as playwright:
        chromium: PlaywrightBrowser = playwright.chromium.launch()
        # Without scripts nothing can be sent unless something is clicked.
        context: BrowserContext = chromium.new_context(java_script_enabled=False)
        context.set_default_timeout(TIMEOUT_SECONDS * 1000)
        try:
            yield CarrierBrowser(context, site_url, invoice_number)
        finally:
            chromium.close()


class CarrierBrowser:
    """Runs actions on one page, and refuses every request that is not needed for the invoice."""

    def __init__(self, context: BrowserContext, site_url: str, invoice_number: str) -> None:
        """Open the start page."""
        self._site_url = site_url
        self._invoice_number = invoice_number
        self._refused: list[str] = []
        self._opened_pages = 0
        # For the whole context, so that a link that opens another window is checked as well.
        context.route("**/*", self._check_request)
        self._page: Page = context.new_page()
        self._page.on("framenavigated", self._count_page)
        try:
            self._page.goto(site_url)
        except PlaywrightError as error:
            raise ToolError(f"the website does not answer: {error.message}") from error

    def run(self, call: ToolCall) -> str:
        """Do one action. A page that is not as expected becomes an answer for the model."""
        try:
            if call.name == "look":
                snapshot: str = self._page.locator("body").aria_snapshot()
                return f"title: {self._page.title()}\n{snapshot}"
            if call.name == "fill_box":
                self._fill_box(call.input["label"], call.input["text"])
                return "done"
            if call.name == "click":
                self._click(call.input["control"])
                return f"done\ntitle: {self._page.title()}"
        except PlaywrightError as error:
            raise ToolError(f"the browser reported: {error.message}") from error
        raise ToolError(f"nothing is known about '{call.name}'")

    def read_state(self) -> ScreenState:
        """Return the title of the page, which is different on every page of the website."""
        try:
            return ScreenState(windows=[self._page.title()], status_bar="")
        except PlaywrightError as error:
            raise ToolError(f"the page could not be read: {error.message}") from error

    def read_page(self) -> PageText:
        """Return the title and the tables, without anything that a person could not see."""
        return PageText(
            title=self._page.title(),
            tables=[
                (
                    " ".join(table.locator("caption:visible").all_inner_texts()),
                    [
                        row.locator("th:visible, td:visible").all_inner_texts()
                        for row in table.locator("tr:visible").all()
                    ],
                )
                for table in self._page.locator("table:visible").all()
            ],
        )

    def _fill_box(self, label: str, text: str) -> None:
        """Replace the text in a box, then read it back."""
        box: Locator = _only_one(
            self._page.get_by_role("textbox", name=label, exact=True), f"box '{label}'"
        )
        box.fill(text)
        if box.input_value() != text:
            raise ToolError(f"box '{label}' holds '{box.input_value()}', expected '{text}'")

    def _click(self, name: str) -> None:
        """Click a button or link, and wait for the page that it opens."""
        control: Locator = _only_one(
            self._page.get_by_role("button", name=name, exact=True).or_(
                self._page.get_by_role("link", name=name, exact=True)
            ),
            f"button or link '{name}'",
        )
        self._refused.clear()
        pages_before: int = self._opened_pages
        control.click()
        # The click returns before the next page is there, and the old title would then be read.
        deadline: float = time.monotonic() + TIMEOUT_SECONDS
        while self._opened_pages == pages_before and not self._refused:
            if time.monotonic() > deadline:
                raise ToolError(f"clicking '{name}' opened no page")
            self._page.wait_for_timeout(POLL_MILLISECONDS)
        if self._refused:
            raise ToolError(f"blocked: the website may only be read, not {self._refused[0]}")
        self._page.wait_for_load_state()
        # The browser follows a redirect without asking again, so look where it ended.
        if not self._is_allowed("GET", self._page.url):
            raise ToolError(f"blocked: '{name}' led to {self._page.url}")

    def _check_request(self, route: Route) -> None:
        """Let a request through, or stop it before it leaves the browser."""
        if self._is_allowed(route.request.method, route.request.url):
            route.continue_()
            return
        self._refused.append(f"{route.request.method} {route.request.url}")
        # "aborted" leaves the old page open. Other reasons replace it with an error page.
        route.abort("aborted")

    def _is_allowed(self, method: str, url: str) -> bool:
        """Apply the rules for this website and this invoice."""
        return is_allowed_request(method, url, self._site_url, self._invoice_number)

    def _count_page(self, frame: Frame) -> None:
        """Notice that another page was opened."""
        self._opened_pages += 1


def _only_one(found: Locator, description: str) -> Locator:
    """Return the control if exactly one matches, and raise otherwise."""
    # Not waited for: the page has loaded and runs no scripts, so nothing more will appear.
    count: int = found.count()
    if count != 1:
        raise ToolError(f"expected exactly 1 {description}, found {count}")
    return found
