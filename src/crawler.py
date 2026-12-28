"""Sequential web crawler for M1 (URL discovery on books.toscrape.com).

Discovers unique book detail URLs by traversing catalogue pagination
sequentially via ``ul.pager li.next a``, persists raw catalogue HTML bytes
under ``data/raw/catalogue/``, and emits the frozen M1 -> M2 manifest at
``data/processed/urls.csv``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import math
import os
import re
import sys
import tempfile
import time
from collections import deque
from collections.abc import Callable, MutableMapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://books.toscrape.com/"
DEFAULT_OUTPUT_CSV = Path("data/processed/urls.csv")
DEFAULT_RAW_DIR = Path("data/raw/catalogue")
DEFAULT_USER_AGENT = "books-scraping-ri-student-project/1.0"
MIN_DELAY_SECONDS = 1.0
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_MAX_REDIRECTS = 5
ANNOUNCED_BOOK_COUNT = 1000
BOOK_LINK_SELECTOR = "article.product_pod h3 a"
NEXT_PAGE_SELECTOR = "ul.pager li.next a"

CSV_COLUMNS: tuple[str, ...] = ("doc_id", "source_url", "catalogue_url", "discovered_at")
ALLOWED_HTML_MEDIA_TYPES: frozenset[str] = frozenset({"text/html", "application/xhtml+xml"})
EXCLUDED_ASSET_EXTENSIONS: tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".css",
    ".js",
)
VOID_HTML_TAGS: frozenset[str] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
STALE_PAGE_FILENAME_RE = re.compile(r"^page_\d+\.html$")
ANNOUNCED_INT_RE = re.compile(r"^\d{1,3}(?:,\d{3})*$|^\d+$")


def _parse_finite_float(value: Any, name: str, *, strictly_positive: bool) -> float:
    """Validate and convert a configuration value to a finite float."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a numeric value, got bool")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if strictly_positive and numeric <= 0.0:
        raise ValueError(f"{name} must be > 0, got {numeric}")
    if not strictly_positive and numeric < 0.0:
        raise ValueError(f"{name} must be >= 0, got {numeric}")
    return numeric


def _parse_non_negative_int(value: Any, name: str) -> int:
    """Validate and convert an integer configuration value >= 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer >= 0, got {value!r}")
    if value < 0:
        raise ValueError(f"{name} must be >= 0, got {value}")
    return value


@dataclass
class CrawlerConfig:
    """Runtime configuration for sequential catalogue crawling."""

    base_url: str = DEFAULT_BASE_URL
    output_csv: Path = DEFAULT_OUTPUT_CSV
    raw_dir: Path = DEFAULT_RAW_DIR
    user_agent: str = DEFAULT_USER_AGENT
    delay_seconds: float = MIN_DELAY_SECONDS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    max_redirects: int = DEFAULT_MAX_REDIRECTS
    backoff_base: float = 1.0
    max_pages: int | None = None
    allowed_host: str = "books.toscrape.com"

    def __post_init__(self) -> None:
        self.base_url = str(self.base_url).strip()
        self.output_csv = Path(self.output_csv)
        self.raw_dir = Path(self.raw_dir)
        self.user_agent = str(self.user_agent).strip() or DEFAULT_USER_AGENT
        self.allowed_host = str(self.allowed_host).strip().lower()

        delay = _parse_finite_float(self.delay_seconds, "delay_seconds", strictly_positive=False)
        self.delay_seconds = max(delay, MIN_DELAY_SECONDS)

        self.timeout_seconds = _parse_finite_float(
            self.timeout_seconds, "timeout_seconds", strictly_positive=True
        )
        self.backoff_base = _parse_finite_float(
            self.backoff_base, "backoff_base", strictly_positive=True
        )
        self.max_retries = _parse_non_negative_int(self.max_retries, "max_retries")
        self.max_redirects = _parse_non_negative_int(self.max_redirects, "max_redirects")

        if self.max_pages is not None:
            self.max_pages = _parse_non_negative_int(self.max_pages, "max_pages")


@dataclass(frozen=True)
class UrlRecord:
    """Single row of the frozen ``data/processed/urls.csv`` contract."""

    doc_id: str
    source_url: str
    catalogue_url: str
    discovered_at: str


@dataclass(frozen=True)
class CrawlError:
    """Structured error entry recorded during crawling."""

    url: str
    error_type: str
    message: str
    http_status: int | None = None


@dataclass
class CrawlStats:
    """Execution summary and diagnostics for a crawl run."""

    pages_crawled: int = 0
    unique_urls_found: int = 0
    duplicates_discarded: int = 0
    duplicate_book_urls: int = 0
    duplicate_page_urls: int = 0
    errors: list[CrawlError] = field(default_factory=list)
    expected_books: int = ANNOUNCED_BOOK_COUNT
    announced_books: int | None = None
    count_difference: int = -ANNOUNCED_BOOK_COUNT
    raw_files_saved: list[Path] = field(default_factory=list)
    output_csv: Path = DEFAULT_OUTPUT_CSV

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation of the crawl stats."""
        return {
            "pages_crawled": self.pages_crawled,
            "unique_urls_found": self.unique_urls_found,
            "duplicates_discarded": self.duplicates_discarded,
            "duplicate_book_urls": self.duplicate_book_urls,
            "duplicate_page_urls": self.duplicate_page_urls,
            "errors": [asdict(err) for err in self.errors],
            "expected_books": self.expected_books,
            "announced_books": self.announced_books,
            "count_difference": self.count_difference,
            "raw_files_saved": [str(path) for path in self.raw_files_saved],
            "output_csv": str(self.output_csv),
        }


def load_crawler_config(env_file: Path | None = Path(".env"), **overrides: Any) -> CrawlerConfig:
    """Load crawler configuration from optional ``.env``, environment, and overrides."""
    if env_file is not None:
        env_path = Path(env_file)
        if env_path.is_file():
            load_dotenv(dotenv_path=env_path, override=False)

    env_user_agent = os.environ.get("SCRAPER_USER_AGENT", "").strip() or DEFAULT_USER_AGENT

    raw_delay = os.environ.get("SCRAPER_DELAY_SECONDS", "").strip()
    if raw_delay:
        env_delay = max(
            _parse_finite_float(raw_delay, "SCRAPER_DELAY_SECONDS", strictly_positive=False),
            MIN_DELAY_SECONDS,
        )
    else:
        env_delay = MIN_DELAY_SECONDS

    raw_timeout = os.environ.get("SCRAPER_TIMEOUT_SECONDS", "").strip()
    if raw_timeout:
        env_timeout = _parse_finite_float(
            raw_timeout, "SCRAPER_TIMEOUT_SECONDS", strictly_positive=True
        )
    else:
        env_timeout = DEFAULT_TIMEOUT_SECONDS

    config_kwargs: dict[str, Any] = {
        "user_agent": env_user_agent,
        "delay_seconds": env_delay,
        "timeout_seconds": env_timeout,
    }

    valid_fields = {
        "base_url",
        "output_csv",
        "raw_dir",
        "user_agent",
        "delay_seconds",
        "timeout_seconds",
        "max_retries",
        "max_redirects",
        "backoff_base",
        "max_pages",
        "allowed_host",
    }
    unknown = sorted(set(overrides) - valid_fields)
    if unknown:
        raise TypeError(f"Unknown config override(s): {', '.join(unknown)}")

    config_kwargs.update(overrides)
    return CrawlerConfig(**config_kwargs)


def compute_doc_id(source_url: str) -> str:
    """Return the deterministic 16-char lowercase hex SHA-256 prefix for ``source_url``."""
    return hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]


def canonicalize_url(url: str, *, normalize_catalogue_root: bool = False) -> str:
    """Canonicalize an HTTP/HTTPS URL by lowercasing scheme/netloc and stripping fragments."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path
    if scheme in {"http", "https"} and path == "":
        path = "/"
    if normalize_catalogue_root and not parts.query and path in {"/index.html", "/catalogue/page-1.html"}:
        path = "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def is_in_scope(url: str, allowed_host: str) -> bool:
    """Return True iff ``url`` is an in-scope HTTP/HTTPS non-asset URL on ``allowed_host``."""
    target_host = allowed_host.strip().lower()
    if not target_host:
        return False
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in {"http", "https"}:
        return False
    hostname = parts.hostname
    if hostname is None or hostname.lower() != target_host:
        return False
    if parts.path.lower().endswith(EXCLUDED_ASSET_EXTENSIONS):
        return False
    return True


def parse_retry_after(header_value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse HTTP ``Retry-After`` header (numeric seconds or RFC HTTP-date) in seconds >= 0."""
    if header_value is None:
        return None
    raw = str(header_value).strip()
    if not raw:
        return None

    try:
        numeric = float(raw)
    except ValueError:
        numeric = None

    if numeric is not None:
        if not math.isfinite(numeric):
            return None
        return max(0.0, numeric)

    try:
        retry_dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if retry_dt is None:
        return None

    if retry_dt.tzinfo is None:
        retry_dt = retry_dt.replace(tzinfo=timezone.utc)
    else:
        retry_dt = retry_dt.astimezone(timezone.utc)

    if now is None:
        current_utc = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        current_utc = now.replace(tzinfo=timezone.utc)
    else:
        current_utc = now.astimezone(timezone.utc)

    return max(0.0, (retry_dt - current_utc).total_seconds())


class _CatalogueHTMLParser(HTMLParser):
    """Stdlib HTMLParser fallback with selector parity to BeautifulSoup for M1."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._stack: list[tuple[str, frozenset[str]]] = []
        self.raw_book_hrefs: list[str] = []
        self.raw_next_hrefs: list[str] = []
        self.announced_books: int | None = None
        self._capturing_strong = False
        self._strong_depth = 0
        self._strong_chunks: list[str] = []

    def _has_ancestor_sequence(self, *requirements: tuple[str, str | None]) -> bool:
        idx = 0
        for tag_name, classes in self._stack:
            req_tag, req_class = requirements[idx]
            if tag_name == req_tag and (req_class is None or req_class in classes):
                idx += 1
                if idx == len(requirements):
                    return True
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower == "li":
            for idx in range(len(self._stack) - 1, -1, -1):
                ancestor_tag = self._stack[idx][0]
                if ancestor_tag in {"ul", "ol", "menu"}:
                    break
                if ancestor_tag == "li":
                    del self._stack[idx:]
                    if self._capturing_strong and len(self._stack) < self._strong_depth:
                        self._finalize_strong()
                    break

        attr_map: dict[str, str] = {}
        for key, value in attrs:
            if key is not None and value is not None:
                key_lower = key.lower()
                if key_lower not in attr_map:
                    attr_map[key_lower] = value

        class_tokens = frozenset(attr_map.get("class", "").split())

        if tag_lower == "a":
            href = attr_map.get("href")
            if href is not None:
                if self._has_ancestor_sequence(("article", "product_pod"), ("h3", None)):
                    self.raw_book_hrefs.append(href)
                if self._has_ancestor_sequence(("ul", "pager"), ("li", "next")):
                    self.raw_next_hrefs.append(href)

        if (
            tag_lower == "strong"
            and self.announced_books is None
            and not self._capturing_strong
            and self._has_ancestor_sequence(("form", "form-horizontal"),)
        ):
            self._capturing_strong = True
            self._strong_depth = len(self._stack) + 1
            self._strong_chunks = []

        if tag_lower not in VOID_HTML_TAGS:
            self._stack.append((tag_lower, class_tokens))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        tag_lower = tag.lower()
        if tag_lower not in VOID_HTML_TAGS:
            self.handle_endtag(tag_lower)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in VOID_HTML_TAGS:
            return
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == tag_lower:
                del self._stack[idx:]
                break
        if self._capturing_strong and len(self._stack) < self._strong_depth:
            self._finalize_strong()

    def handle_data(self, data: str) -> None:
        if self._capturing_strong:
            self._strong_chunks.append(data)

    def _finalize_strong(self) -> None:
        self._capturing_strong = False
        text = "".join(self._strong_chunks).strip()
        self._strong_chunks = []
        if self.announced_books is None and ANNOUNCED_INT_RE.match(text):
            self.announced_books = int(text.replace(",", ""))


def _extract_links_with_bs4(html: str) -> tuple[list[str], list[str], int | None]:
    from bs4 import BeautifulSoup

    try:
        import lxml  # noqa: F401

        parser_name = "lxml"
    except ImportError:
        parser_name = "html.parser"

    soup = BeautifulSoup(html, parser_name)

    raw_book_hrefs: list[str] = []
    for anchor in soup.select(BOOK_LINK_SELECTOR):
        href = anchor.get("href")
        if isinstance(href, str):
            raw_book_hrefs.append(href)

    raw_next_hrefs: list[str] = []
    for anchor in soup.select(NEXT_PAGE_SELECTOR):
        href = anchor.get("href")
        if isinstance(href, str):
            raw_next_hrefs.append(href)

    announced_books: int | None = None
    for strong in soup.select("form.form-horizontal strong"):
        text = strong.get_text(strip=True)
        if ANNOUNCED_INT_RE.match(text):
            announced_books = int(text.replace(",", ""))
            break

    return raw_book_hrefs, raw_next_hrefs, announced_books


def _extract_links_with_stdlib(html: str) -> tuple[list[str], list[str], int | None]:
    parser = _CatalogueHTMLParser()
    parser.feed(html)
    parser.close()
    return parser.raw_book_hrefs, parser.raw_next_hrefs, parser.announced_books


def parse_catalogue_page(
    html: str,
    page_url: str,
    *,
    allowed_host: str = "books.toscrape.com",
    use_bs4: bool | None = None,
) -> tuple[list[str], str | None, int | None]:
    """Parse book detail URLs, next pagination URL, and optional announced book count."""
    if use_bs4 is True:
        raw_book_hrefs, raw_next_hrefs, announced_books = _extract_links_with_bs4(html)
    elif use_bs4 is False:
        raw_book_hrefs, raw_next_hrefs, announced_books = _extract_links_with_stdlib(html)
    else:
        try:
            raw_book_hrefs, raw_next_hrefs, announced_books = _extract_links_with_bs4(html)
        except ImportError:
            raw_book_hrefs, raw_next_hrefs, announced_books = _extract_links_with_stdlib(html)

    book_urls: list[str] = []
    for raw_href in raw_book_hrefs:
        href = raw_href.strip()
        if not href or href.startswith("#"):
            continue
        resolved = urljoin(page_url, href)
        canonical = canonicalize_url(resolved, normalize_catalogue_root=False)
        if is_in_scope(canonical, allowed_host):
            book_urls.append(canonical)

    next_url: str | None = None
    for raw_href in raw_next_hrefs:
        href = raw_href.strip()
        if not href or href.startswith("#"):
            continue
        resolved = urljoin(page_url, href)
        canonical = canonicalize_url(resolved, normalize_catalogue_root=True)
        if is_in_scope(canonical, allowed_host):
            next_url = canonical
            break

    return book_urls, next_url, announced_books


@dataclass
class _FetchState:
    """Mutable rate-limiting state shared across sequential fetches."""

    last_request_at: float | None = None
    just_slept_for_retry: bool = False


def _wait_for_rate_limit(
    state: _FetchState,
    delay_seconds: float,
    sleep_fn: Callable[[float], None],
    clock_fn: Callable[[], float],
) -> None:
    if state.just_slept_for_retry:
        state.just_slept_for_retry = False
        return
    if state.last_request_at is None:
        return
    elapsed = max(0.0, clock_fn() - state.last_request_at)
    remaining = delay_seconds - elapsed
    if remaining > 0.0:
        sleep_fn(remaining)


def _fetch_with_policy(
    url: str,
    *,
    config: CrawlerConfig,
    session: Any,
    state: _FetchState,
    sleep_fn: Callable[[float], None],
    clock_fn: Callable[[], float],
    now_fn: Callable[[], datetime],
    allowed_host: str,
) -> tuple[Any | None, str, CrawlError | None]:
    """Fetch ``url`` sequentially with rate limiting, bounded retries, and redirect checks."""
    non_retryable_exceptions = (
        requests.exceptions.InvalidURL,
        requests.exceptions.URLRequired,
        requests.exceptions.TooManyRedirects,
    )

    for attempt in range(config.max_retries + 1):
        current_url = url
        seen_hops: set[str] = {canonicalize_url(current_url, normalize_catalogue_root=False)}
        resp: Any = None
        retry_needed = False
        retry_after_seconds: float | None = None
        terminal_error: CrawlError | None = None

        for redirect_count in range(config.max_redirects + 1):
            _wait_for_rate_limit(state, config.delay_seconds, sleep_fn, clock_fn)
            try:
                resp = session.get(
                    current_url,
                    timeout=config.timeout_seconds,
                    allow_redirects=False,
                )
                state.last_request_at = clock_fn()
            except non_retryable_exceptions as exc:
                state.last_request_at = clock_fn()
                terminal_error = CrawlError(
                    url=current_url,
                    error_type=type(exc).__name__,
                    message=str(exc),
                    http_status=None,
                )
                break
            except (
                requests.exceptions.Timeout,
                requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.RequestException,
            ) as exc:
                state.last_request_at = clock_fn()
                if attempt < config.max_retries:
                    retry_needed = True
                    retry_after_seconds = None
                else:
                    terminal_error = CrawlError(
                        url=current_url,
                        error_type=type(exc).__name__,
                        message=str(exc),
                        http_status=None,
                    )
                break

            status_code = int(resp.status_code)
            headers = getattr(resp, "headers", None) or {}

            if 300 <= status_code < 400:
                location = headers.get("Location") or headers.get("location")
                if not isinstance(location, str) or not location.strip():
                    terminal_error = CrawlError(
                        url=current_url,
                        error_type="InvalidRedirect",
                        message=f"HTTP {status_code} redirect missing Location header",
                        http_status=status_code,
                    )
                    break
                if redirect_count >= config.max_redirects:
                    terminal_error = CrawlError(
                        url=current_url,
                        error_type="TooManyRedirects",
                        message=f"Exceeded max_redirects ({config.max_redirects})",
                        http_status=status_code,
                    )
                    break

                next_hop = urljoin(current_url, location.strip())
                next_hop_canon = canonicalize_url(next_hop, normalize_catalogue_root=False)
                if not is_in_scope(next_hop_canon, allowed_host):
                    terminal_error = CrawlError(
                        url=url,
                        error_type="OutOfScopeRedirect",
                        message=f"Redirect target out of scope: {next_hop_canon}",
                        http_status=status_code,
                    )
                    break
                if next_hop_canon in seen_hops:
                    terminal_error = CrawlError(
                        url=url,
                        error_type="RedirectLoop",
                        message=f"Redirect cycle detected at: {next_hop_canon}",
                        http_status=status_code,
                    )
                    break

                seen_hops.add(next_hop_canon)
                current_url = next_hop_canon
                continue

            if status_code == 429 or 500 <= status_code < 600:
                if attempt < config.max_retries:
                    retry_needed = True
                    raw_retry_after = headers.get("Retry-After") or headers.get("retry-after")
                    retry_after_seconds = parse_retry_after(raw_retry_after, now=now_fn())
                else:
                    terminal_error = CrawlError(
                        url=current_url,
                        error_type="HTTPError",
                        message=f"HTTP {status_code} after {config.max_retries} retries",
                        http_status=status_code,
                    )
                break

            if not (200 <= status_code < 300):
                terminal_error = CrawlError(
                    url=current_url,
                    error_type="HTTPError",
                    message=f"Non-retryable HTTP status {status_code}",
                    http_status=status_code,
                )
                break

            # 2xx response
            resp_url = getattr(resp, "url", None)
            if isinstance(resp_url, str) and resp_url.strip():
                resp_url_canon = canonicalize_url(resp_url, normalize_catalogue_root=False)
                if not is_in_scope(resp_url_canon, allowed_host):
                    terminal_error = CrawlError(
                        url=url,
                        error_type="OutOfScopeRedirect",
                        message=f"Response URL out of scope: {resp_url_canon}",
                        http_status=status_code,
                    )
                    break
                final_url = resp_url_canon
            else:
                final_url = current_url

            raw_ct = headers.get("Content-Type") or headers.get("content-type")
            if isinstance(raw_ct, str) and raw_ct.strip():
                media_type = raw_ct.split(";", 1)[0].strip().lower()
                if media_type not in ALLOWED_HTML_MEDIA_TYPES:
                    terminal_error = CrawlError(
                        url=final_url,
                        error_type="InvalidContentType",
                        message=f"Expected HTML Content-Type, got {raw_ct!r}",
                        http_status=status_code,
                    )
                    break

            return resp, final_url, None

        if terminal_error is not None:
            return None, current_url, terminal_error

        if retry_needed and attempt < config.max_retries:
            backoff = config.backoff_base * (2**attempt)
            wait_seconds = max(backoff, retry_after_seconds or 0.0, config.delay_seconds)
            sleep_fn(wait_seconds)
            state.last_request_at = clock_fn()
            state.just_slept_for_retry = True

    return None, url, CrawlError(
        url=url,
        error_type="RetryExhausted",
        message=f"Exhausted {config.max_retries} retries",
        http_status=None,
    )


def _write_urls_csv(output_csv: Path, records: Sequence[UrlRecord]) -> None:
    """Write ``urls.csv`` in UTF-8 without BOM atomically within ``output_csv.parent``."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=output_csv.parent,
            prefix=".urls_",
            suffix=".csv.tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            writer = csv.writer(handle)
            writer.writerow(CSV_COLUMNS)
            for record in records:
                writer.writerow(
                    (
                        record.doc_id,
                        record.source_url,
                        record.catalogue_url,
                        record.discovered_at,
                    )
                )
        os.replace(tmp_path, output_csv)
    except BaseException:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _format_utc_timestamp(now_fn: Callable[[], datetime]) -> str:
    current = now_fn()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    else:
        current = current.astimezone(timezone.utc)
    return current.replace(microsecond=0).isoformat()


def crawl_catalogue(
    config: CrawlerConfig | None = None,
    *,
    session: requests.Session | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock_fn: Callable[[], float] = time.monotonic,
    now_fn: Callable[[], datetime] | None = None,
) -> CrawlStats:
    """Crawl catalogue pagination sequentially and emit ``urls.csv`` + raw HTML pages."""
    cfg = config if config is not None else CrawlerConfig()
    utc_now_fn: Callable[[], datetime] = now_fn if now_fn is not None else (lambda: datetime.now(timezone.utc))
    allowed_host = cfg.allowed_host

    errors: list[CrawlError] = []
    records: list[UrlRecord] = []
    raw_files_saved: list[Path] = []
    pages_crawled = 0
    duplicate_book_urls = 0
    duplicate_page_urls = 0
    announced_books: int | None = None

    start_url = canonicalize_url(cfg.base_url, normalize_catalogue_root=True)
    if not is_in_scope(start_url, allowed_host):
        errors.append(
            CrawlError(
                url=cfg.base_url,
                error_type="InvalidStartURL",
                message=f"Start URL is invalid or out of scope for host {allowed_host!r}: {cfg.base_url!r}",
                http_status=None,
            )
        )
        try:
            _write_urls_csv(cfg.output_csv, records)
        except OSError as exc:
            errors.append(
                CrawlError(
                    url=str(cfg.output_csv),
                    error_type=type(exc).__name__,
                    message=f"Failed to write output CSV: {exc}",
                )
            )
        return CrawlStats(
            pages_crawled=0,
            unique_urls_found=0,
            duplicates_discarded=0,
            duplicate_book_urls=0,
            duplicate_page_urls=0,
            errors=errors,
            expected_books=ANNOUNCED_BOOK_COUNT,
            announced_books=None,
            count_difference=-ANNOUNCED_BOOK_COUNT,
            raw_files_saved=raw_files_saved,
            output_csv=cfg.output_csv,
        )

    raw_dir_ready = False
    try:
        cfg.raw_dir.mkdir(parents=True, exist_ok=True)
        for existing in cfg.raw_dir.iterdir():
            if existing.is_file() and STALE_PAGE_FILENAME_RE.match(existing.name):
                existing.unlink()
        raw_dir_ready = True
    except OSError as exc:
        errors.append(
            CrawlError(
                url=str(cfg.raw_dir),
                error_type=type(exc).__name__,
                message=f"Failed to prepare raw_dir: {exc}",
            )
        )

    owns_session = session is None
    active_session: Any = requests.Session() if owns_session else session
    headers_attr = getattr(active_session, "headers", None)
    if isinstance(headers_attr, MutableMapping):
        headers_attr.setdefault("User-Agent", cfg.user_agent)

    visited: set[str] = set()
    queue: deque[str] = deque([start_url])
    queued: set[str] = {start_url}
    seen_books: set[str] = set()
    fetch_state = _FetchState()

    try:
        while queue and (cfg.max_pages is None or pages_crawled < cfg.max_pages):
            page_url = queue.popleft()
            queued.discard(page_url)

            if page_url in visited:
                duplicate_page_urls += 1
                continue
            visited.add(page_url)

            resp, final_url, fetch_err = _fetch_with_policy(
                page_url,
                config=cfg,
                session=active_session,
                state=fetch_state,
                sleep_fn=sleep_fn,
                clock_fn=clock_fn,
                now_fn=utc_now_fn,
                allowed_host=allowed_host,
            )
            if fetch_err is not None or resp is None:
                if fetch_err is not None:
                    errors.append(fetch_err)
                continue

            final_catalogue_url = canonicalize_url(final_url, normalize_catalogue_root=True)
            if final_catalogue_url != page_url:
                if final_catalogue_url in visited:
                    duplicate_page_urls += 1
                    continue
                visited.add(final_catalogue_url)

            raw_bytes = getattr(resp, "content", b"")
            if not isinstance(raw_bytes, (bytes, bytearray)):
                errors.append(
                    CrawlError(
                        url=final_url,
                        error_type="InvalidResponseContent",
                        message="HTTP response content is not bytes",
                        http_status=getattr(resp, "status_code", None),
                    )
                )
                continue

            try:
                html = bytes(raw_bytes).decode("utf-8")
            except UnicodeDecodeError as exc:
                errors.append(
                    CrawlError(
                        url=final_url,
                        error_type="UnicodeDecodeError",
                        message=f"UTF-8 decoding failed: {exc}",
                        http_status=getattr(resp, "status_code", None),
                    )
                )
                continue

            if not raw_dir_ready:
                errors.append(
                    CrawlError(
                        url=final_url,
                        error_type="OSError",
                        message=f"Cannot save raw HTML because raw_dir is unavailable: {cfg.raw_dir}",
                    )
                )
                continue

            raw_file = cfg.raw_dir / f"page_{pages_crawled + 1:03d}.html"
            try:
                raw_file.write_bytes(bytes(raw_bytes))
            except OSError as exc:
                errors.append(
                    CrawlError(
                        url=final_url,
                        error_type=type(exc).__name__,
                        message=f"Failed to save raw HTML {raw_file}: {exc}",
                    )
                )
                continue

            raw_files_saved.append(raw_file)
            pages_crawled += 1

            book_urls, next_url, page_announced = parse_catalogue_page(
                html,
                final_url,
                allowed_host=allowed_host,
            )
            if announced_books is None and page_announced is not None:
                announced_books = page_announced

            discovered_at = _format_utc_timestamp(utc_now_fn)
            for book_url in book_urls:
                if book_url in seen_books:
                    duplicate_book_urls += 1
                else:
                    seen_books.add(book_url)
                    records.append(
                        UrlRecord(
                            doc_id=compute_doc_id(book_url),
                            source_url=book_url,
                            catalogue_url=final_catalogue_url,
                            discovered_at=discovered_at,
                        )
                    )

            if next_url is not None:
                if next_url in visited or next_url in queued:
                    duplicate_page_urls += 1
                else:
                    queue.append(next_url)
                    queued.add(next_url)
    finally:
        if owns_session and hasattr(active_session, "close"):
            active_session.close()

    try:
        _write_urls_csv(cfg.output_csv, records)
    except OSError as exc:
        errors.append(
            CrawlError(
                url=str(cfg.output_csv),
                error_type=type(exc).__name__,
                message=f"Failed to write output CSV: {exc}",
            )
        )

    unique_urls_found = len(records)
    duplicates_discarded = duplicate_book_urls + duplicate_page_urls
    count_difference = unique_urls_found - ANNOUNCED_BOOK_COUNT

    stats = CrawlStats(
        pages_crawled=pages_crawled,
        unique_urls_found=unique_urls_found,
        duplicates_discarded=duplicates_discarded,
        duplicate_book_urls=duplicate_book_urls,
        duplicate_page_urls=duplicate_page_urls,
        errors=errors,
        expected_books=ANNOUNCED_BOOK_COUNT,
        announced_books=announced_books,
        count_difference=count_difference,
        raw_files_saved=raw_files_saved,
        output_csv=cfg.output_csv,
    )

    logger.info(
        "Crawl finished: pages_crawled=%d unique_urls_found=%d duplicates_discarded=%d "
        "errors=%d count_difference=%d",
        stats.pages_crawled,
        stats.unique_urls_found,
        stats.duplicates_discarded,
        len(stats.errors),
        stats.count_difference,
    )
    if stats.unique_urls_found != stats.expected_books:
        logger.info(
            "Book count discrepancy vs expected %d: unique_urls_found=%d (diff=%+d, announced=%s)",
            stats.expected_books,
            stats.unique_urls_found,
            stats.count_difference,
            stats.announced_books,
        )

    return stats


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``python -m src.crawler``."""
    parser = argparse.ArgumentParser(
        prog="python -m src.crawler",
        description="Sequential M1 catalogue crawler for books.toscrape.com.",
    )
    parser.add_argument("--base-url", type=str, default=None, help="Starting catalogue URL.")
    parser.add_argument("--output-csv", type=Path, default=None, help="Output CSV path.")
    parser.add_argument("--raw-dir", type=Path, default=None, help="Raw HTML output directory.")
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help="Minimum delay in seconds between requests (clamped to >= 1.0).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="HTTP request timeout in seconds (> 0).",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help="Maximum retries on transient HTTP/network failures.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional cap on number of catalogue pages to crawl.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for M1 crawler."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    overrides: dict[str, Any] = {}
    if args.base_url is not None:
        overrides["base_url"] = args.base_url
    if args.output_csv is not None:
        overrides["output_csv"] = args.output_csv
    if args.raw_dir is not None:
        overrides["raw_dir"] = args.raw_dir
    if args.delay is not None:
        overrides["delay_seconds"] = args.delay
    if args.timeout is not None:
        overrides["timeout_seconds"] = args.timeout
    if args.max_retries is not None:
        overrides["max_retries"] = args.max_retries
    if args.max_pages is not None:
        overrides["max_pages"] = args.max_pages

    try:
        config = load_crawler_config(**overrides)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    stats = crawl_catalogue(config)
    print(json.dumps(stats.to_dict(), indent=2, ensure_ascii=False))
    return 0 if len(stats.errors) == 0 and stats.pages_crawled > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
