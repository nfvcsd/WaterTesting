"""Browser tests for the GitHub Pages converter.

They need a built site and Playwright's Chromium:

    uv run scripts/build_site.py
    uv run --group e2e playwright install chromium
    SITE_DIR=_site uv run --group e2e pytest tests/e2e

Without SITE_DIR (or Playwright) they are skipped, so plain ``pytest`` stays fast.
"""

from __future__ import annotations

import functools
import os
import threading
import time
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from openpyxl import load_workbook

from tests.conftest import OVERLAP, SAMPLE_DATALOG, SAMPLE_READINGS

playwright_api = pytest.importorskip("playwright.sync_api")

SITE_DIR = os.environ.get("SITE_DIR")
pytestmark = pytest.mark.skipif(not SITE_DIR, reason="set SITE_DIR to a built site to run")

READY_TIMEOUT_MS = 60_000


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def site_url() -> Iterator[str]:
    handler = functools.partial(QuietHandler, directory=str(Path(SITE_DIR).resolve()))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser() -> Iterator[object]:
    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser, site_url):
    """A loaded page with the converter ready, recording any off-site requests."""
    context = browser.new_context(accept_downloads=True)
    page = context.new_page()
    page.off_site_requests = []
    page.console_errors = []
    page.on(
        "request",
        lambda request: (
            None
            if request.url.startswith((site_url, "blob:", "data:"))
            else page.off_site_requests.append(request.url)
        ),
    )
    page.on(
        "console",
        lambda message: (
            page.console_errors.append(message.text) if message.type == "error" else None
        ),
    )
    page.goto(site_url)
    playwright_api.expect(page.locator("#status")).to_have_text(
        "Ready. Choose one or more datalogs to begin.", timeout=READY_TIMEOUT_MS
    )
    yield page
    context.close()


def create_reports(page, expected: int) -> list:
    """Click Create and wait for ``expected`` downloads."""
    downloads = []
    # Playwright needs a Python function here; a bound builtin like list.append fails.
    page.on("download", lambda download: downloads.append(download))  # noqa: PLW0108
    page.click("#convert")
    playwright_api.expect(page.locator("#result")).to_be_visible()
    deadline = time.monotonic() + 10
    while len(downloads) < expected and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    assert len(downloads) == expected
    return downloads


def saved_workbook(download, folder: Path):
    path = folder / download.suggested_filename
    download.save_as(path)
    return load_workbook(path)


def test_converts_one_datalog(page, tmp_path):
    page.set_input_files("#datalog", SAMPLE_DATALOG)
    page.fill("#min-chlorine", "0.2")

    playwright_api.expect(page.locator("#merge-option")).to_be_hidden()
    playwright_api.expect(page.locator("#convert")).to_have_text("Create report")
    (download,) = create_reports(page, expected=1)

    assert download.suggested_filename == "2023-12-28_to_2024-01-17.xlsx"
    workbook = saved_workbook(download, tmp_path)
    assert workbook.sheetnames == ["Daily Summary", "About"]
    assert workbook["Daily Summary"].max_row == 22  # header + 21 days

    playwright_api.expect(page.locator("#result-heading")).to_have_text("Report ready")
    playwright_api.expect(page.locator("#report-list")).to_contain_text("21 days")
    playwright_api.expect(page.locator("#report-list .warning")).to_contain_text("12/30/2023")


def test_two_datalogs_make_two_spreadsheets_by_default(page, split_sample, tmp_path):
    page.set_input_files("#datalog", list(split_sample))

    playwright_api.expect(page.locator("#file-list li")).to_have_count(2)
    playwright_api.expect(page.locator("#merge-option")).to_be_visible()
    playwright_api.expect(page.locator("#merge")).not_to_be_checked()
    playwright_api.expect(page.locator("#convert")).to_have_text("Create 2 reports")

    downloads = create_reports(page, expected=2)

    names = {download.suggested_filename for download in downloads}
    assert len(names) == 2
    rows = [saved_workbook(d, tmp_path)["Daily Summary"].max_row for d in downloads]
    assert all(row > 1 for row in rows)
    playwright_api.expect(page.locator("#result-heading")).to_have_text("2 reports ready")


def test_combine_makes_one_spreadsheet(page, split_sample, tmp_path):
    page.set_input_files("#datalog", list(split_sample))
    page.check("#merge")
    playwright_api.expect(page.locator("#convert")).to_have_text("Create combined report")

    (download,) = create_reports(page, expected=1)

    assert download.suggested_filename == "2023-12-28_to_2024-01-17.xlsx"
    workbook = saved_workbook(download, tmp_path)
    assert workbook["Daily Summary"].max_row == 22  # same 21 days as the original export
    report_text = page.locator("#report-list").inner_text()
    assert f"{SAMPLE_READINGS:,} readings" in report_text
    assert "combined from 2 files" in report_text
    assert f"{OVERLAP} overlapping readings counted once" in report_text


def test_files_can_be_added_in_steps_and_removed(page, split_sample):
    first, second = split_sample
    page.set_input_files("#datalog", first)
    page.set_input_files("#datalog", second)
    playwright_api.expect(page.locator("#file-list li")).to_have_count(2)

    page.click("text=Remove >> nth=0")

    playwright_api.expect(page.locator("#file-list li")).to_have_count(1)
    playwright_api.expect(page.locator("#file-list")).to_contain_text("second.xml")
    playwright_api.expect(page.locator("#merge-option")).to_be_hidden()


def test_bad_file_is_listed_and_the_rest_still_convert(page, tmp_path):
    wrong = tmp_path / "notes.xml"
    wrong.write_text("<Notes>hello</Notes>")
    page.set_input_files("#datalog", [SAMPLE_DATALOG, wrong])

    create_reports(page, expected=1)

    playwright_api.expect(page.locator("#error-list")).to_contain_text(
        "notes.xml: This doesn't look like a CL17sc"
    )


def test_explains_a_file_that_is_not_a_datalog(page, tmp_path):
    wrong = tmp_path / "notes.xml"
    wrong.write_text("<Notes>hello</Notes>")

    page.set_input_files("#datalog", wrong)
    create_reports(page, expected=0)

    playwright_api.expect(page.locator("#result-heading")).to_have_text("No report was made")
    playwright_api.expect(page.locator("#error-list")).to_contain_text("doesn't look like a CL17sc")


def test_rejects_non_xml_files(page, tmp_path):
    spreadsheet = tmp_path / "report.xlsx"
    spreadsheet.write_bytes(b"PK")

    page.set_input_files("#datalog", spreadsheet)

    playwright_api.expect(page.locator("#status")).to_contain_text("isn't an .xml file")
    assert page.locator("#convert").is_disabled()


def test_nothing_is_fetched_from_other_sites(page, split_sample):
    page.set_input_files("#datalog", list(split_sample))
    create_reports(page, expected=2)

    assert page.off_site_requests == []
    assert page.console_errors == []
