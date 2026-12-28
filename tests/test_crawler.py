"""Offline unit and integration acceptance tests for M1 crawler (src/crawler.py).

All tests run 100% offline using local HTML fixtures under tests/fixtures/m1/
and mocked requests.Session / sleep_fn / clock_fn / now_fn.
"""

from __future__ import annotations

import csv
import hashlib
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import pytest
import requests
from requests.structures import CaseInsensitiveDict

from src.crawler import (
    ANNOUNCED_BOOK_COUNT,
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_USER_AGENT,
    MIN_DELAY_SECONDS,
    CrawlError,
    CrawlerConfig,
    CrawlStats,
    build_arg_parser,
    canonicalize_url,
    compute_doc_id,
    crawl_catalogue,
    is_in_scope,
    load_crawler_config,
    main,
    parse_catalogue_page,
    parse_retry_after,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "m1"
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
DOC_ID_RE = re.compile(r"^[0-9a-f]{16}$")


def _load_fixture_bytes(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


def _build_catalogue_html(
    book_hrefs: list[str],
    *,
    next_href: str | None = None,
    announced: int | None = 1000,
    nested_h3: bool = False,
    next_class: str = "next",
    include_pager: bool = True,
) -> bytes:
    cards: list[str] = []
    for idx, href in enumerate(book_hrefs, start=1):
        link_html = f'<a href="{href}" title="Book {idx}">Book {idx}</a>'
        heading = f"<h3><span>{link_html}</span></h3>" if nested_h3 else f"<h3>{link_html}</h3>"
        cards.append(
            f'<li><article class="product_pod">{heading}'
            f'<p class="price_color">£10.{idx:02d}</p></article></li>'
        )
    form_html = (
        f'<form class="form-horizontal"><strong>{announced}</strong> results.</form>'
        if announced is not None
        else ""
    )
    pager_html = ""
    if include_pager:
        next_li = f'<li class="{next_class}"><a href="{next_href}">next</a></li>' if next_href is not None else ""
        pager_html = f'<ul class="pager"><li class="current">Page 1</li>{next_li}</ul>'

    html = (
        "<!DOCTYPE html><html><head>"
        '<meta http-equiv="content-type" content="text/html; charset=UTF-8" />'
        "</head><body>"
        f"{form_html}<hr/>"
        f'<ol class="row">{"".join(cards)}</ol>'
        f"{pager_html}"
        "</body></html>"
    )
    return html.encode("utf-8")


class FakeResponse:
    """Minimal requests.Response double preserving raw bytes vs ISO-8859-1 .text trap."""

    def __init__(
        self,
        *,
        status_code: int = 200,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
        url: str = DEFAULT_BASE_URL,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.headers = CaseInsensitiveDict(headers or {"Content-Type": "text/html"})
        self.url = url
        content_type = self.headers.get("Content-Type", "")
        if "charset=" in content_type.lower():
            self.encoding: str | None = content_type.lower().split("charset=")[-1].split(";")[0].strip()
        else:
            # Mirror real requests behavior when server omits charset in Content-Type.
            self.encoding = "ISO-8859-1"

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding or "ISO-8859-1", errors="replace")

    @property
    def is_redirect(self) -> bool:
        return self.status_code in {301, 302, 303, 307, 308} and "Location" in self.headers


class FakeSession:
    """Deterministic offline double for requests.Session."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes: dict[str, list[Any]] = {}
        for url, outcome in routes.items():
            self.routes[url] = list(outcome) if isinstance(outcome, list) else [outcome]
        self.headers: dict[str, str] = {}
        self.requested_urls: list[str] = []
        self.timeouts: list[float | None] = []
        self.closed = False

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True

    def _pop_outcome(self, url: str) -> Any:
        if url not in self.routes:
            return FakeResponse(status_code=404, content=b"Not Found", url=url)
        outcomes = self.routes[url]
        return outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requested_urls.append(url)
        self.timeouts.append(kwargs.get("timeout"))
        allow_redirects = kwargs.get("allow_redirects", True)

        current_url = url
        for _ in range(5):
            outcome = self._pop_outcome(current_url)
            if isinstance(outcome, Exception):
                raise outcome
            resp: FakeResponse = outcome
            if not allow_redirects or not resp.is_redirect:
                return resp
            current_url = urljoin(current_url, resp.headers["Location"])
            self.requested_urls.append(current_url)
        return FakeResponse(status_code=500, content=b"Too many redirects", url=current_url)


class FakeClock:
    """Deterministic clock_fn + sleep_fn pair with zero real sleeping."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += max(0.0, seconds)


# ---------------------------------------------------------------------------
# 1. Happy-path multi-page pagination with relative links
# ---------------------------------------------------------------------------


def test_happy_path_multipage_pagination_relative_links(tmp_path: Path) -> None:
    p1_bytes = _load_fixture_bytes("catalogue_page_1.html")
    p2_bytes = _load_fixture_bytes("catalogue_page_2.html")
    p3_bytes = _load_fixture_bytes("catalogue_page_3.html")

    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(
                content=p1_bytes,
                url="https://books.toscrape.com/",
            ),
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                content=p2_bytes,
                url="https://books.toscrape.com/catalogue/page-2.html",
            ),
            "https://books.toscrape.com/catalogue/page-3.html": FakeResponse(
                content=p3_bytes,
                url="https://books.toscrape.com/catalogue/page-3.html",
            ),
        }
    )
    clock = FakeClock()
    fixed_now = datetime(2026, 12, 28, 18, 35, 0, tzinfo=timezone.utc)
    output_csv = tmp_path / "processed" / "urls.csv"
    raw_dir = tmp_path / "raw" / "catalogue"
    config = CrawlerConfig(output_csv=output_csv, raw_dir=raw_dir)

    stats = crawl_catalogue(
        config,
        session=session,
        sleep_fn=clock.sleep,
        clock_fn=clock.clock,
        now_fn=lambda: fixed_now,
    )

    assert stats.pages_crawled == 3
    assert stats.unique_urls_found == 6
    assert stats.duplicates_discarded == 0
    assert stats.duplicate_book_urls == 0
    assert stats.duplicate_page_urls == 0
    assert stats.errors == []
    assert stats.announced_books == 1000
    assert session.headers.get("User-Agent") == DEFAULT_USER_AGENT
    assert clock.sleeps == [1.0, 1.0]

    # Raw bytes saved unmodified in deterministic order.
    assert (raw_dir / "page_001.html").read_bytes() == p1_bytes
    assert (raw_dir / "page_002.html").read_bytes() == p2_bytes
    assert (raw_dir / "page_003.html").read_bytes() == p3_bytes

    # Never follows side categories or images.
    assert all("category/books" not in u and not u.endswith(".jpg") for u in session.requested_urls)

    # Exact frozen CSV schema, UTF-8 without BOM, deterministic doc_id & timestamps.
    raw_csv = output_csv.read_bytes()
    assert not raw_csv.startswith(b"\xef\xbb\xbf")

    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))

    assert rows[0] == ["doc_id", "source_url", "catalogue_url", "discovered_at"]
    expected_pairs = [
        (
            "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/1000-places-to-see-before-you-die_1/index.html",
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/shakespeares-sonnets_989/index.html",
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/sharp-objects_997/index.html",
            "https://books.toscrape.com/catalogue/page-2.html",
        ),
        (
            "https://books.toscrape.com/catalogue/in-her-wake_980/index.html",
            "https://books.toscrape.com/catalogue/page-2.html",
        ),
        (
            "https://books.toscrape.com/catalogue/the-black-maria_991/index.html",
            "https://books.toscrape.com/catalogue/page-3.html",
        ),
    ]
    assert len(rows) == 1 + len(expected_pairs)
    for row, (expected_source, expected_cat) in zip(rows[1:], expected_pairs, strict=True):
        doc_id, source_url, catalogue_url, discovered_at = row
        assert source_url == expected_source
        assert catalogue_url == expected_cat
        expected_doc_id = hashlib.sha256(expected_source.encode("utf-8")).hexdigest()[:16]
        assert doc_id == expected_doc_id
        assert doc_id == compute_doc_id(expected_source)
        assert DOC_ID_RE.match(doc_id)
        assert ISO_UTC_RE.match(discovered_at)


# ---------------------------------------------------------------------------
# 2. Final page without li.next / without ul.pager
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixture_name", "start_url", "expected_books"),
    [
        ("catalogue_page_3.html", "https://books.toscrape.com/catalogue/page-3.html", 1),
        (
            "catalogue_no_pager.html",
            "https://books.toscrape.com/catalogue/category/books/travel_2/index.html",
            2,
        ),
    ],
)
def test_terminates_cleanly_without_next_or_pager(
    tmp_path: Path,
    fixture_name: str,
    start_url: str,
    expected_books: int,
) -> None:
    html_bytes = _load_fixture_bytes(fixture_name)
    session = FakeSession({start_url: FakeResponse(content=html_bytes, url=start_url)})
    clock = FakeClock()
    config = CrawlerConfig(
        base_url=start_url,
        output_csv=tmp_path / "urls.csv",
        raw_dir=tmp_path / "raw",
    )

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 1
    assert stats.unique_urls_found == expected_books
    assert stats.errors == []
    assert clock.sleeps == []


# ---------------------------------------------------------------------------
# 3. Duplicate book URLs, #fragment canonicalization & ignored empty/fragment href
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_url", "normalize_root", "expected"),
    [
        (
            "HTTPS://BOOKS.TOSCRAPE.COM/catalogue/book_1/index.html#reviews",
            False,
            "https://books.toscrape.com/catalogue/book_1/index.html",
        ),
        (
            "https://books.toscrape.com",
            False,
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/page-2.html?sort=asc#top",
            True,
            "https://books.toscrape.com/catalogue/page-2.html?sort=asc",
        ),
        (
            "https://books.toscrape.com/index.html",
            True,
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/page-1.html",
            True,
            "https://books.toscrape.com/",
        ),
        (
            "https://books.toscrape.com/catalogue/a-light_1000/index.html",
            False,
            "https://books.toscrape.com/catalogue/a-light_1000/index.html",
        ),
    ],
)
def test_canonicalize_url_rules(raw_url: str, normalize_root: bool, expected: str) -> None:
    assert canonicalize_url(raw_url, normalize_catalogue_root=normalize_root) == expected


def test_duplicate_books_fragments_and_empty_href_ignored_before_urljoin(tmp_path: Path) -> None:
    p1_html = _build_catalogue_html(
        [
            "catalogue/book-a_1/index.html",
            "catalogue/book-a_1/index.html#chapter-2",
            "#top",
            "",
            "   ",
        ],
        next_href="catalogue/page-2.html",
    )
    p2_html = _build_catalogue_html(
        [
            "book-a_1/index.html",
            "book-b_2/index.html#summary",
        ],
        next_href=None,
    )

    books_p1, next_p1, _ = parse_catalogue_page(p1_html.decode("utf-8"), "https://books.toscrape.com/")
    assert books_p1 == [
        "https://books.toscrape.com/catalogue/book-a_1/index.html",
        "https://books.toscrape.com/catalogue/book-a_1/index.html",
    ]
    assert next_p1 == "https://books.toscrape.com/catalogue/page-2.html"

    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(content=p1_html, url="https://books.toscrape.com/"),
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                content=p2_html,
                url="https://books.toscrape.com/catalogue/page-2.html",
            ),
        }
    )
    clock = FakeClock()
    output_csv = tmp_path / "urls.csv"
    config = CrawlerConfig(output_csv=output_csv, raw_dir=tmp_path / "raw")

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 2
    assert stats.unique_urls_found == 2
    assert stats.duplicate_book_urls == 2
    assert stats.duplicates_discarded == 2

    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["source_url"] == "https://books.toscrape.com/catalogue/book-a_1/index.html"
    assert rows[0]["catalogue_url"] == "https://books.toscrape.com/"
    assert rows[1]["source_url"] == "https://books.toscrape.com/catalogue/book-b_2/index.html"
    assert rows[1]["catalogue_url"] == "https://books.toscrape.com/catalogue/page-2.html"


# ---------------------------------------------------------------------------
# 4. Pagination cycle protection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cycle_next_href", ["page-1.html", "/", "/index.html", "page-2.html"])
def test_pagination_cycle_protection(tmp_path: Path, cycle_next_href: str) -> None:
    p1_html = _build_catalogue_html(["catalogue/book-1_1/index.html"], next_href="catalogue/page-2.html")
    if cycle_next_href == "page-1.html":
        p2_html = _load_fixture_bytes("catalogue_cycle_page_2.html")
    else:
        p2_html = _build_catalogue_html(["sharp-objects_997/index.html"], next_href=cycle_next_href)

    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(content=p1_html, url="https://books.toscrape.com/"),
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                content=p2_html,
                url="https://books.toscrape.com/catalogue/page-2.html",
            ),
        }
    )
    clock = FakeClock()
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw")

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 2
    assert stats.unique_urls_found == 2
    assert stats.duplicate_page_urls >= 1
    assert stats.duplicates_discarded >= 1
    assert session.requested_urls == [
        "https://books.toscrape.com/",
        "https://books.toscrape.com/catalogue/page-2.html",
    ]


def test_self_loop_on_root_page(tmp_path: Path) -> None:
    p1_html = _build_catalogue_html(["catalogue/book-1_1/index.html"], next_href="index.html")
    session = FakeSession(
        {"https://books.toscrape.com/": FakeResponse(content=p1_html, url="https://books.toscrape.com/")}
    )
    clock = FakeClock()
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw")

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 1
    assert stats.duplicate_page_urls == 1
    assert len(session.requested_urls) == 1


# ---------------------------------------------------------------------------
# 5. External/out-of-scope links ignored AND HTTP 302 redirect handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://books.toscrape.com/catalogue/a_1/index.html", True),
        ("http://BOOKS.TOSCRAPE.COM/catalogue/page-2.html", True),
        ("https://evil.example.com/catalogue/a_1/index.html", False),
        ("https://sub.books.toscrape.com/", False),
        ("mailto:user@books.toscrape.com", False),
        ("javascript:void(0)", False),
        ("data:text/html,hi", False),
        ("https://books.toscrape.com/media/cache/cover.jpg", False),
        ("https://books.toscrape.com/media/cache/cover.PNG", False),
        ("https://books.toscrape.com/media/cache/cover.webp", False),
    ],
)
def test_is_in_scope_rules(url: str, expected: bool) -> None:
    assert is_in_scope(url, "books.toscrape.com") is expected


def test_external_links_and_external_next_ignored(tmp_path: Path) -> None:
    p1_html = _build_catalogue_html(
        [
            "catalogue/in-scope_1/index.html",
            "https://evil.example.com/catalogue/evil_2/index.html",
            "mailto:info@books.toscrape.com",
            "javascript:void(0)",
            "media/cache/thumb.jpg",
        ],
        next_href="https://external.example.org/page-2.html",
    )
    session = FakeSession(
        {"https://books.toscrape.com/": FakeResponse(content=p1_html, url="https://books.toscrape.com/")}
    )
    clock = FakeClock()
    output_csv = tmp_path / "urls.csv"
    config = CrawlerConfig(output_csv=output_csv, raw_dir=tmp_path / "raw")

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 1
    assert stats.unique_urls_found == 1
    assert stats.errors == []
    assert session.requested_urls == ["https://books.toscrape.com/"]


def test_http_302_in_scope_redirect_updates_final_url(tmp_path: Path) -> None:
    p2_bytes = _load_fixture_bytes("catalogue_page_2.html").replace(
        b'<li class="next"><a href="page-3.html">next</a></li>',
        b"",
    )
    start_url = "https://books.toscrape.com/old-entry"
    final_url = "https://books.toscrape.com/catalogue/page-2.html"
    session = FakeSession(
        {
            start_url: FakeResponse(
                status_code=302,
                headers={"Location": "/catalogue/page-2.html"},
                url=start_url,
            ),
            final_url: FakeResponse(status_code=200, content=p2_bytes, url=final_url),
        }
    )
    clock = FakeClock()
    output_csv = tmp_path / "urls.csv"
    config = CrawlerConfig(base_url=start_url, output_csv=output_csv, raw_dir=tmp_path / "raw")

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 1
    assert stats.unique_urls_found == 2
    assert stats.errors == []

    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["source_url"] == "https://books.toscrape.com/catalogue/sharp-objects_997/index.html"
    assert rows[0]["catalogue_url"] == final_url


def test_http_302_external_redirect_blocked_before_external_request(tmp_path: Path) -> None:
    external_target = "https://evil.example.com/landing.html"
    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(
                status_code=302,
                headers={"Location": external_target},
                url="https://books.toscrape.com/",
            ),
            external_target: FakeResponse(
                status_code=200,
                content=_build_catalogue_html(["book_1/index.html"]),
                url=external_target,
            ),
        }
    )
    clock = FakeClock()
    raw_dir = tmp_path / "raw"
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=raw_dir)

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert external_target not in session.requested_urls
    assert stats.pages_crawled == 0
    assert stats.unique_urls_found == 0
    assert len(stats.errors) == 1
    assert isinstance(stats.errors[0], CrawlError)
    assert not (raw_dir / "page_001.html").exists()


# ---------------------------------------------------------------------------
# 6. Explicit UTF-8 decoding (no mojibake) & Content-Type charset handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("content_type", ["text/html", "text/html; charset=utf-8", "application/xhtml+xml"])
def test_explicit_utf8_decoding_without_mojibake(tmp_path: Path, content_type: str) -> None:
    p1_bytes = _load_fixture_bytes("catalogue_page_1.html").replace(
        b'<li class="next"><a href="catalogue/page-2.html">next</a></li>',
        b"",
    )
    resp = FakeResponse(
        content=p1_bytes,
        headers={"Content-Type": content_type},
        url="https://books.toscrape.com/",
    )
    if "charset=" not in content_type:
        # Confirm our FakeResponse reproduces requests' ISO-8859-1 mojibake trap on .text.
        assert "Â£26.08" in resp.text

    session = FakeSession({"https://books.toscrape.com/": resp})
    clock = FakeClock()
    raw_dir = tmp_path / "raw"
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=raw_dir)

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 1
    assert stats.errors == []
    saved_bytes = (raw_dir / "page_001.html").read_bytes()
    assert saved_bytes == p1_bytes
    saved_text = saved_bytes.decode("utf-8")
    assert "£26.08" in saved_text
    assert "Café &amp; Año" in saved_text
    assert "Â£" not in saved_text


def test_invalid_utf8_bytes_record_error_without_saving(tmp_path: Path) -> None:
    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(
                content=b"\xff\xfe\x80\x81",
                headers={"Content-Type": "text/html"},
                url="https://books.toscrape.com/",
            )
        }
    )
    clock = FakeClock()
    raw_dir = tmp_path / "raw"
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=raw_dir)

    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 0
    assert len(stats.errors) == 1
    assert not (raw_dir / "page_001.html").exists()


# ---------------------------------------------------------------------------
# 7. Rate limiting floor, NaN/Inf rejection, no double-sleep & no trailing sleep
# ---------------------------------------------------------------------------


def test_rate_limit_floor_enforced_in_config_and_crawl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCRAPER_DELAY_SECONDS", "0.1")
    loaded = load_crawler_config(env_file=tmp_path / "missing.env")
    assert loaded.delay_seconds == MIN_DELAY_SECONDS

    direct = CrawlerConfig(delay_seconds=0.0, output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw")
    assert direct.delay_seconds == MIN_DELAY_SECONDS

    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href="catalogue/page-2.html")
    p2 = _build_catalogue_html(["b2_2/index.html"], next_href=None)
    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(content=p1, url="https://books.toscrape.com/"),
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                content=p2,
                url="https://books.toscrape.com/catalogue/page-2.html",
            ),
        }
    )
    clock = FakeClock()
    stats = crawl_catalogue(direct, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 2
    assert len(clock.sleeps) == 1
    assert clock.sleeps[0] >= 1.0


@pytest.mark.parametrize("bad_float", [float("nan"), float("inf"), float("-inf")])
def test_nan_and_inf_rejected_in_config_and_retry_after(tmp_path: Path, bad_float: float) -> None:
    with pytest.raises(ValueError):
        CrawlerConfig(delay_seconds=bad_float)
    with pytest.raises(ValueError):
        CrawlerConfig(timeout_seconds=bad_float)
    with pytest.raises(ValueError):
        CrawlerConfig(backoff_base=bad_float)
    with pytest.raises(ValueError):
        load_crawler_config(env_file=tmp_path / "missing.env", timeout_seconds=bad_float)

    assert parse_retry_after(str(bad_float)) is None


def test_no_double_sleep_on_retry_and_no_sleep_after_exhausted_retries(tmp_path: Path) -> None:
    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href="catalogue/page-2.html")
    p2 = _build_catalogue_html(["b2_2/index.html"], next_href=None)

    session = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(content=p1, url="https://books.toscrape.com/"),
            "https://books.toscrape.com/catalogue/page-2.html": [
                FakeResponse(status_code=503, headers={"Retry-After": "3"}, url="https://books.toscrape.com/catalogue/page-2.html"),
                FakeResponse(content=p2, url="https://books.toscrape.com/catalogue/page-2.html"),
            ],
        }
    )
    clock = FakeClock()
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw", max_retries=2)
    stats = crawl_catalogue(config, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)

    assert stats.pages_crawled == 2
    assert stats.errors == []
    # Exactly 1 inter-request sleep (1.0s) before page-2 attempt 0, and 1 retry sleep (3.0s) before attempt 1.
    assert clock.sleeps == [1.0, 3.0]

    # Exhausted retries: 3 attempts total -> exactly 2 retry sleeps, NO sleep after final failure.
    session_fail = FakeSession(
        {"https://books.toscrape.com/": [requests.Timeout("t1"), requests.Timeout("t2"), requests.Timeout("t3")]}
    )
    clock_fail = FakeClock()
    config_fail = CrawlerConfig(
        output_csv=tmp_path / "fail.csv",
        raw_dir=tmp_path / "raw_fail",
        max_retries=2,
        backoff_base=1.0,
    )
    stats_fail = crawl_catalogue(config_fail, session=session_fail, sleep_fn=clock_fail.sleep, clock_fn=clock_fail.clock)

    assert stats_fail.pages_crawled == 0
    assert len(stats_fail.errors) == 1
    assert stats_fail.errors[0].http_status is None
    assert clock_fail.sleeps == [1.0, 2.0]


# ---------------------------------------------------------------------------
# 8. Retries, exponential backoff & Retry-After (numeric & HTTP-date)
# ---------------------------------------------------------------------------


def test_parse_retry_after_numeric_http_date_naive_now_and_invalid() -> None:
    aware_now = datetime(2026, 12, 28, 18, 35, 0, tzinfo=timezone.utc)
    naive_now = datetime(2026, 12, 28, 18, 35, 0)

    assert parse_retry_after("5") == 5.0
    assert parse_retry_after("0") == 0.0
    assert parse_retry_after("-3") == 0.0
    assert parse_retry_after("Mon, 28 Dec 2026 18:35:10 GMT", now=aware_now) == pytest.approx(10.0)
    assert parse_retry_after("Mon, 28 Dec 2026 18:35:10 GMT", now=naive_now) == pytest.approx(10.0)
    assert parse_retry_after("Mon, 28 Dec 2026 18:34:00 GMT", now=aware_now) == 0.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("   ") is None
    assert parse_retry_after("not-a-date") is None


def test_retry_429_numeric_and_503_http_date_and_timeout_recovery(tmp_path: Path) -> None:
    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href="catalogue/page-2.html")
    p2 = _build_catalogue_html(["b2_2/index.html"], next_href="page-3.html")
    p3 = _build_catalogue_html(["b3_3/index.html"], next_href=None)

    fixed_now = datetime(2026, 12, 28, 18, 35, 0, tzinfo=timezone.utc)
    session = FakeSession(
        {
            "https://books.toscrape.com/": [
                FakeResponse(status_code=429, headers={"Retry-After": "5"}, url="https://books.toscrape.com/"),
                FakeResponse(content=p1, url="https://books.toscrape.com/"),
            ],
            "https://books.toscrape.com/catalogue/page-2.html": [
                FakeResponse(
                    status_code=503,
                    headers={"Retry-After": "Mon, 28 Dec 2026 18:35:07 GMT"},
                    url="https://books.toscrape.com/catalogue/page-2.html",
                ),
                FakeResponse(content=p2, url="https://books.toscrape.com/catalogue/page-2.html"),
            ],
            "https://books.toscrape.com/catalogue/page-3.html": [
                requests.Timeout("read timed out"),
                FakeResponse(content=p3, url="https://books.toscrape.com/catalogue/page-3.html"),
            ],
        }
    )
    clock = FakeClock()
    config = CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw", max_retries=2)

    stats = crawl_catalogue(
        config,
        session=session,
        sleep_fn=clock.sleep,
        clock_fn=clock.clock,
        now_fn=lambda: fixed_now,
    )

    assert stats.pages_crawled == 3
    assert stats.unique_urls_found == 3
    assert stats.errors == []
    # Sleeps: 5.0 (429 retry), 1.0 (before p2), 7.0 (503 HTTP-date retry), 1.0 (before p3), 1.0 (timeout retry)
    assert clock.sleeps == [5.0, 1.0, 7.0, 1.0, 1.0]
    assert all(math.isfinite(s) for s in clock.sleeps)


# ---------------------------------------------------------------------------
# 9. Non-retryable 404, non-HTML, stale cleanup (.gitkeep kept), OSError
# ---------------------------------------------------------------------------


def test_non_retryable_404_and_non_html_content_type(tmp_path: Path) -> None:
    session_404 = FakeSession(
        {"https://books.toscrape.com/": FakeResponse(status_code=404, content=b"Not Found")}
    )
    clock_404 = FakeClock()
    raw_404 = tmp_path / "raw_404"
    stats_404 = crawl_catalogue(
        CrawlerConfig(output_csv=tmp_path / "404.csv", raw_dir=raw_404, max_retries=3),
        session=session_404,
        sleep_fn=clock_404.sleep,
        clock_fn=clock_404.clock,
    )
    assert len(session_404.requested_urls) == 1
    assert clock_404.sleeps == []
    assert stats_404.pages_crawled == 0
    assert len(stats_404.errors) == 1
    assert stats_404.errors[0].http_status == 404
    assert not (raw_404 / "page_001.html").exists()

    session_json = FakeSession(
        {
            "https://books.toscrape.com/": FakeResponse(
                status_code=200,
                content=b'{"error": "unexpected"}',
                headers={"Content-Type": "application/json"},
            )
        }
    )
    clock_json = FakeClock()
    raw_json = tmp_path / "raw_json"
    stats_json = crawl_catalogue(
        CrawlerConfig(output_csv=tmp_path / "json.csv", raw_dir=raw_json, max_retries=3),
        session=session_json,
        sleep_fn=clock_json.sleep,
        clock_fn=clock_json.clock,
    )
    assert len(session_json.requested_urls) == 1
    assert stats_json.pages_crawled == 0
    assert len(stats_json.errors) == 1
    assert not (raw_json / "page_001.html").exists()


def test_stale_raw_pages_cleaned_preserving_gitkeep(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / ".gitkeep").write_text("", encoding="utf-8")
    (raw_dir / "page_004.html").write_bytes(b"stale")

    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href=None)
    session = FakeSession({"https://books.toscrape.com/": FakeResponse(content=p1)})
    clock = FakeClock()
    stats = crawl_catalogue(
        CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=raw_dir),
        session=session,
        sleep_fn=clock.sleep,
        clock_fn=clock.clock,
    )

    assert stats.pages_crawled == 1
    assert (raw_dir / "page_001.html").is_file()
    assert (raw_dir / ".gitkeep").is_file()
    assert not (raw_dir / "page_004.html").exists()


def test_oserror_raw_write_failure_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href=None)
    session = FakeSession({"https://books.toscrape.com/": FakeResponse(content=p1)})
    clock = FakeClock()

    def fail_write_bytes(self: Path, data: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", fail_write_bytes)

    stats = crawl_catalogue(
        CrawlerConfig(output_csv=tmp_path / "urls.csv", raw_dir=tmp_path / "raw"),
        session=session,
        sleep_fn=clock.sleep,
        clock_fn=clock.clock,
    )

    assert stats.pages_crawled == 0
    assert stats.raw_files_saved == []
    assert len(stats.errors) == 1


# ---------------------------------------------------------------------------
# 10. Parser parity test: stdlib HTMLParser (use_bs4=False) vs BeautifulSoup (use_bs4=True)
# ---------------------------------------------------------------------------


def test_parse_catalogue_page_stdlib_fallback() -> None:
    html = _load_fixture_bytes("catalogue_complex_parity.html").decode("utf-8")
    books, next_url, announced = parse_catalogue_page(
        html,
        "https://books.toscrape.com/",
        use_bs4=False,
    )
    assert books == [
        "https://books.toscrape.com/catalogue/nested-wrapper-book_10/index.html",
        "https://books.toscrape.com/catalogue/normal-book_11/index.html",
        "https://books.toscrape.com/catalogue/normal-book_11/index.html",
    ]
    assert next_url == "https://books.toscrape.com/catalogue/page-3.html?sort=asc"
    assert announced == 1000


def test_parse_catalogue_page_bs4_and_stdlib_parity() -> None:
    pytest.importorskip("bs4")
    html = _load_fixture_bytes("catalogue_complex_parity.html").decode("utf-8")
    stdlib_result = parse_catalogue_page(html, "https://books.toscrape.com/", use_bs4=False)
    bs4_result = parse_catalogue_page(html, "https://books.toscrape.com/", use_bs4=True)
    assert bs4_result == stdlib_result


# ---------------------------------------------------------------------------
# 11. CrawlStats & 1,000-book discrepancy check
# ---------------------------------------------------------------------------


def test_crawl_stats_and_1000_book_discrepancy(tmp_path: Path) -> None:
    p1 = _build_catalogue_html(
        ["catalogue/b1_1/index.html", "catalogue/b2_2/index.html"],
        announced=1000,
    )
    session = FakeSession({"https://books.toscrape.com/": FakeResponse(content=p1)})
    clock = FakeClock()
    output_csv = tmp_path / "urls.csv"
    stats = crawl_catalogue(
        CrawlerConfig(output_csv=output_csv, raw_dir=tmp_path / "raw"),
        session=session,
        sleep_fn=clock.sleep,
        clock_fn=clock.clock,
    )

    assert isinstance(stats, CrawlStats)
    assert stats.expected_books == ANNOUNCED_BOOK_COUNT == 1000
    assert stats.announced_books == 1000
    assert stats.unique_urls_found == 2
    assert stats.count_difference == 2 - 1000
    assert stats.output_csv == output_csv
    assert len(stats.raw_files_saved) == 1

    payload = stats.to_dict()
    assert payload["pages_crawled"] == 1
    assert payload["unique_urls_found"] == 2
    assert payload["duplicates_discarded"] == 0
    assert payload["expected_books"] == 1000
    assert payload["count_difference"] == -998
    assert isinstance(payload["errors"], list)


# ---------------------------------------------------------------------------
# 12. Config without .env, invalid/out-of-scope start_url, and CLI main()
# ---------------------------------------------------------------------------


def test_load_crawler_config_without_env_and_invalid_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in ("SCRAPER_USER_AGENT", "SCRAPER_DELAY_SECONDS", "SCRAPER_TIMEOUT_SECONDS"):
        monkeypatch.delenv(var, raising=False)

    cfg = load_crawler_config(env_file=tmp_path / "does_not_exist.env")
    assert cfg.base_url == DEFAULT_BASE_URL
    assert cfg.user_agent == DEFAULT_USER_AGENT
    assert cfg.delay_seconds == MIN_DELAY_SECONDS
    assert cfg.timeout_seconds == DEFAULT_TIMEOUT_SECONDS

    env_path = tmp_path / ".env"
    env_path.write_text(
        "SCRAPER_USER_AGENT=custom-agent/2.0\n"
        "SCRAPER_DELAY_SECONDS=0.25\n"
        "SCRAPER_TIMEOUT_SECONDS=20\n",
        encoding="utf-8",
    )
    cfg_from_env = load_crawler_config(env_file=env_path)
    assert cfg_from_env.user_agent == "custom-agent/2.0"
    assert cfg_from_env.delay_seconds == MIN_DELAY_SECONDS
    assert cfg_from_env.timeout_seconds == 20.0

    with pytest.raises(ValueError):
        load_crawler_config(env_file=None, timeout_seconds=0)
    with pytest.raises(ValueError):
        load_crawler_config(env_file=None, max_retries=-1)
    with pytest.raises(ValueError):
        load_crawler_config(env_file=None, backoff_base=0)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not-a-url",
        "ftp://books.toscrape.com/",
        "https://evil.example.com/",
    ],
)
def test_invalid_or_out_of_scope_start_url_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad_url: str,
) -> None:
    session = FakeSession({})
    clock = FakeClock()
    cfg = load_crawler_config(
        env_file=None,
        base_url=bad_url,
        output_csv=tmp_path / "urls.csv",
        raw_dir=tmp_path / "raw",
    )
    stats = crawl_catalogue(cfg, session=session, sleep_fn=clock.sleep, clock_fn=clock.clock)
    assert stats.pages_crawled == 0
    assert stats.unique_urls_found == 0
    assert len(stats.errors) == 1
    assert stats.errors[0].error_type == "InvalidStartURL"
    assert session.requested_urls == []

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(requests, "Session", lambda: FakeSession({}))
    rc = main(
        [
            "--base-url",
            bad_url,
            "--output-csv",
            str(tmp_path / "cli_bad.csv"),
            "--raw-dir",
            str(tmp_path / "cli_bad_raw"),
        ]
    )
    assert rc == 1


def test_cli_arg_parser_and_main_success_and_error_exit_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)  # Ensure no .env exists in cwd.
    for var in ("SCRAPER_USER_AGENT", "SCRAPER_DELAY_SECONDS", "SCRAPER_TIMEOUT_SECONDS"):
        monkeypatch.delenv(var, raising=False)

    parser = build_arg_parser()
    parsed = parser.parse_args(["--max-pages", "2", "--delay", "1.5"])
    assert parsed.max_pages == 2
    assert parsed.delay == 1.5

    p1 = _build_catalogue_html(["catalogue/b1_1/index.html"], next_href="catalogue/page-2.html")
    ok_session = FakeSession({"https://books.toscrape.com/": FakeResponse(content=p1)})
    monkeypatch.setattr(requests, "Session", lambda: ok_session)
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    out_csv = tmp_path / "cli_urls.csv"
    raw_dir = tmp_path / "cli_raw"
    rc_ok = main(
        [
            "--output-csv",
            str(out_csv),
            "--raw-dir",
            str(raw_dir),
            "--max-pages",
            "1",
        ]
    )
    assert rc_ok == 0
    assert out_csv.is_file()
    assert (raw_dir / "page_001.html").is_file()

    # Error exit code 1 on 404.
    err_session = FakeSession({"https://books.toscrape.com/": FakeResponse(status_code=404)})
    monkeypatch.setattr(requests, "Session", lambda: err_session)
    rc_err = main(
        [
            "--output-csv",
            str(tmp_path / "err_urls.csv"),
            "--raw-dir",
            str(tmp_path / "err_raw"),
        ]
    )
    assert rc_err == 1

    # Error exit code 1 when output_csv cannot be written (path is an existing directory).
    bad_csv_dir = tmp_path / "not_a_file"
    bad_csv_dir.mkdir()
    ok_session_2 = FakeSession({"https://books.toscrape.com/": FakeResponse(content=p1)})
    monkeypatch.setattr(requests, "Session", lambda: ok_session_2)
    rc_oserr = main(
        [
            "--output-csv",
            str(bad_csv_dir),
            "--raw-dir",
            str(tmp_path / "cli_raw_2"),
            "--max-pages",
            "1",
        ]
    )
    assert rc_oserr == 1


# ---------------------------------------------------------------------------
# 13. Adversarial & boundary probes (Gate 2 empirical checks)
# ---------------------------------------------------------------------------


def test_parse_catalogue_page_adversarial_links_entities_traversal_and_schemes() -> None:
    html = """
    <html><body>
      <ol class="row">
        <li>
          <article class="product_pod">
            <p class="badge">New
            <h3><a>Missing Href</a></h3>
            <h3><a href="catalogue/entities_1/index.html?a=1&amp;b=2#top">Entities</a></h3>
            <article class="product_pod">
              <h3><a href="../../catalogue/nested_2/index.html">Nested Traversal</a></h3>
            </article>
          </article>
        </li>
        <li>
          <article class="product_pod">
            <h3><a href="HTTPS://BOOKS.TOSCRAPE.COM/catalogue/upper_3/index.html">Upper</a></h3>
          </article>
        </li>
        <li>
          <article class="product_pod">
            <h3><a href="data:text/html,hi">Data</a></h3>
            <h3><a href="javascript:void(0)">JS</a></h3>
            <h3><a href="mailto:test@books.toscrape.com">Mail</a></h3>
            <h3><a href="media/cache/cover.jpg?size=large">JPG</a></h3>
          </article>
        </li>
      </ol>
      <ul class="pager">
        <li class="next"><a href="../../catalogue/page-1.html#frag">next</a></li>
      </ul>
    </body></html>
    """
    books, next_url, announced = parse_catalogue_page(
        html,
        "https://books.toscrape.com/catalogue/sub/page-2.html",
        use_bs4=False,
    )
    assert books == [
        "https://books.toscrape.com/catalogue/sub/catalogue/entities_1/index.html?a=1&b=2",
        "https://books.toscrape.com/catalogue/nested_2/index.html",
        "https://books.toscrape.com/catalogue/upper_3/index.html",
    ]
    assert next_url == "https://books.toscrape.com/"
    assert announced is None


def test_parse_catalogue_page_unclosed_li_implicitly_closes_sibling_li() -> None:
    html = """
    <html><body>
      <ol class="row">
        <li>
          <article class="product_pod">
            <h3><a href="book-1_1/index.html">Book 1</a></h3>
        <li>
          <div class="promo">
            <h3><a href="promo_99/index.html">Promo Link Not A Book</a></h3>
          </div>
        </li>
      </ol>
      <ul class="pager">
        <li class="previous"><a href="page-1.html">previous</a>
        <li class="next"><span>disabled</span>
        <li class="other"><a href="page-99.html">other</a>
      </ul>
    </body></html>
    """
    books, next_url, _ = parse_catalogue_page(
        html,
        "https://books.toscrape.com/catalogue/page-2.html",
        use_bs4=False,
    )
    assert books == ["https://books.toscrape.com/catalogue/book-1_1/index.html"]
    assert next_url is None


def test_redirect_relative_location_fragment_and_rate_limit_boundaries(tmp_path: Path) -> None:
    p_final = _build_catalogue_html(["b1_1/index.html"], next_href="page-3.html")
    p3 = _build_catalogue_html(["b2_2/index.html"], next_href=None)

    # Relative 301 + 302 with #fragment
    session_redir = FakeSession(
        {
            "https://books.toscrape.com/catalogue/sub/start.html": FakeResponse(
                status_code=301,
                headers={"Location": "../page-2.html"},
                url="https://books.toscrape.com/catalogue/sub/start.html",
            ),
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                status_code=302,
                headers={"Location": "https://books.toscrape.com/catalogue/page-2b.html#frag"},
                url="https://books.toscrape.com/catalogue/page-2.html",
            ),
            "https://books.toscrape.com/catalogue/page-2b.html": FakeResponse(
                status_code=200,
                content=p_final,
                url="https://books.toscrape.com/catalogue/page-2b.html",
            ),
            "https://books.toscrape.com/catalogue/page-3.html": FakeResponse(
                status_code=200,
                content=p3,
                url="https://books.toscrape.com/catalogue/page-3.html",
            ),
        }
    )
    clock_redir = FakeClock()
    stats_redir = crawl_catalogue(
        CrawlerConfig(
            base_url="https://books.toscrape.com/catalogue/sub/start.html",
            output_csv=tmp_path / "redir.csv",
            raw_dir=tmp_path / "raw_redir",
        ),
        session=session_redir,
        sleep_fn=clock_redir.sleep,
        clock_fn=clock_redir.clock,
    )
    assert stats_redir.pages_crawled == 2
    assert stats_redir.unique_urls_found == 2
    assert stats_redir.errors == []

    # 302 back to same URL with #fragment triggers RedirectLoop cleanly
    session_self_redir = FakeSession(
        {
            "https://books.toscrape.com/catalogue/page-2.html": FakeResponse(
                status_code=302,
                headers={"Location": "https://books.toscrape.com/catalogue/page-2.html#frag"},
                url="https://books.toscrape.com/catalogue/page-2.html",
            )
        }
    )
    clock_self = FakeClock()
    stats_self = crawl_catalogue(
        CrawlerConfig(
            base_url="https://books.toscrape.com/catalogue/page-2.html",
            output_csv=tmp_path / "self_redir.csv",
            raw_dir=tmp_path / "raw_self_redir",
        ),
        session=session_self_redir,
        sleep_fn=clock_self.sleep,
        clock_fn=clock_self.clock,
    )
    assert stats_self.pages_crawled == 0
    assert len(stats_self.errors) == 1
    assert stats_self.errors[0].error_type == "RedirectLoop"

    # max_retries=0 fails immediately without sleeping
    session_no_retry = FakeSession(
        {"https://books.toscrape.com/": FakeResponse(status_code=429, headers={"Retry-After": "10"})}
    )
    clock_no_retry = FakeClock()
    stats_no_retry = crawl_catalogue(
        CrawlerConfig(
            output_csv=tmp_path / "no_retry.csv",
            raw_dir=tmp_path / "raw_no_retry",
            max_retries=0,
        ),
        session=session_no_retry,
        sleep_fn=clock_no_retry.sleep,
        clock_fn=clock_no_retry.clock,
    )
    assert stats_no_retry.pages_crawled == 0
    assert len(stats_no_retry.errors) == 1
    assert stats_no_retry.errors[0].http_status == 429
    assert clock_no_retry.sleeps == []

    # max_pages=0 makes zero HTTP requests and emits header-only CSV
    session_mp0 = FakeSession(
        {"https://books.toscrape.com/": FakeResponse(content=_build_catalogue_html(["catalogue/b1_1/index.html"]))}
    )
    clock_mp0 = FakeClock()
    csv_mp0 = tmp_path / "mp0.csv"
    stats_mp0 = crawl_catalogue(
        CrawlerConfig(output_csv=csv_mp0, raw_dir=tmp_path / "raw_mp0", max_pages=0),
        session=session_mp0,
        sleep_fn=clock_mp0.sleep,
        clock_fn=clock_mp0.clock,
    )
    assert stats_mp0.pages_crawled == 0
    assert stats_mp0.errors == []
    assert session_mp0.requested_urls == []
    assert csv_mp0.read_text(encoding="utf-8").splitlines() == [
        "doc_id,source_url,catalogue_url,discovered_at"
    ]

    # Retry-After past / "0" / "nan" / "inf" still enforce backoff & delay_seconds >= 1.0
    fixed_now = datetime(2026, 12, 28, 18, 35, 0, tzinfo=timezone.utc)
    for ra_value in ("Mon, 28 Dec 2026 18:30:00 GMT", "0", "nan", "inf"):
        sess_ra = FakeSession(
            {
                "https://books.toscrape.com/": [
                    FakeResponse(status_code=429, headers={"Retry-After": ra_value}),
                    FakeResponse(content=_build_catalogue_html(["catalogue/b1_1/index.html"])),
                ]
            }
        )
        clk_ra = FakeClock()
        st_ra = crawl_catalogue(
            CrawlerConfig(output_csv=tmp_path / f"ra_{ra_value[:3]}.csv", raw_dir=tmp_path / f"raw_ra_{ra_value[:3]}", max_retries=1),
            session=sess_ra,
            sleep_fn=clk_ra.sleep,
            clock_fn=clk_ra.clock,
            now_fn=lambda: fixed_now,
        )
        assert st_ra.pages_crawled == 1
        assert st_ra.errors == []
        assert clk_ra.sleeps == [1.0]
