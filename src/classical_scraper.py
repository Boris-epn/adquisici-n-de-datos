"""Offline classical HTML extractor for M3 (CSS selectors via BeautifulSoup + lxml).

Processes local raw HTML book detail pages previously acquired by M2 under
``data/raw/books/<doc_id>.html`` using the frozen M1 -> M2 manifest
(``data/processed/urls.csv``), without performing any network calls or image
downloads, and emits ``data/processed/books_classical.csv`` (13 canonical
columns, UTF-8 without BOM).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_CSV = Path("data/processed/urls.csv")
DEFAULT_RAW_DIR = Path("data/raw/books")
DEFAULT_CRAWL_LOG_CSV = Path("data/processed/crawl_log.csv")
DEFAULT_OUTPUT_CSV = Path("data/processed/books_classical.csv")
DEFAULT_PARSER = "lxml"
ALLOWED_PARSERS: frozenset[str] = frozenset({"lxml", "html.parser"})

CSV_COLUMNS: tuple[str, ...] = (
    "doc_id",
    "book_id",
    "title",
    "category",
    "description",
    "price",
    "currency",
    "rating",
    "available_stock",
    "number_of_reviews",
    "image_url",
    "source_url",
    "scraped_at",
)

RATING_MAP: dict[str, int] = {
    "One": 1,
    "Two": 2,
    "Three": 3,
    "Four": 4,
    "Five": 5,
}

CURRENCY_SYMBOL_MAP: dict[str, str] = {
    "£": "GBP",
    "$": "USD",
    "€": "EUR",
}

SAFE_DOC_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")

_REQUIRED_MANIFEST_COLUMNS: frozenset[str] = frozenset({"doc_id", "source_url"})
_REQUIRED_CRAWL_LOG_COLUMNS: frozenset[str] = frozenset({"doc_id", "status"})
_PLAIN_DECIMAL_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
_THOUSANDS_DECIMAL_RE = re.compile(r"^[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?$")
_STOCK_AVAILABLE_RE = re.compile(r"\(\s*([0-9]+)\s+available\s*\)", re.IGNORECASE)
_REVIEWS_INT_RE = re.compile(r"^[0-9]+$")
_STRUCTURAL_BOUNDARY_TAGS: frozenset[str] = frozenset(
    {"h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article", "footer"}
)


def _is_valid_http_url(url: str) -> bool:
    if not url:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() in {"http", "https"} and bool(parts.netloc)


def _format_utc_timestamp(now_fn: Callable[[], datetime]) -> str:
    current = now_fn()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    else:
        current = current.astimezone(timezone.utc)
    return current.replace(microsecond=0).isoformat()


@dataclass
class ClassicalScraperConfig:
    """Runtime configuration for offline classical extraction (M3)."""

    manifest_csv: Path = DEFAULT_MANIFEST_CSV
    raw_dir: Path = DEFAULT_RAW_DIR
    output_csv: Path = DEFAULT_OUTPUT_CSV
    crawl_log_csv: Path | None = DEFAULT_CRAWL_LOG_CSV
    report_json: Path | None = None
    parser: str = DEFAULT_PARSER

    def __post_init__(self) -> None:
        self.manifest_csv = Path(self.manifest_csv)
        self.raw_dir = Path(self.raw_dir)
        self.output_csv = Path(self.output_csv)
        if self.crawl_log_csv is not None:
            self.crawl_log_csv = Path(self.crawl_log_csv)
        if self.report_json is not None:
            self.report_json = Path(self.report_json)
        if not isinstance(self.parser, str) or self.parser not in ALLOWED_PARSERS:
            raise ValueError(
                f"Unsupported parser {self.parser!r}; expected one of {sorted(ALLOWED_PARSERS)}"
            )


@dataclass(frozen=True)
class ManifestEntry:
    """Validated manifest entry pairing a safe ``doc_id`` with its ``source_url``."""

    doc_id: str
    source_url: str


@dataclass(frozen=True)
class FieldError:
    """Structured extraction or normalization error for a single field."""

    doc_id: str
    field: str
    error_type: str
    message: str
    raw_value: str | None = None


@dataclass(frozen=True)
class DocumentError:
    """Structured document-level or manifest-row error."""

    doc_id: str
    html_path: str
    error_type: str
    message: str


@dataclass(frozen=True)
class BookRecord:
    """Extracted and normalized 13-field book record."""

    doc_id: str
    book_id: str | None
    title: str | None
    category: str | None
    description: str | None
    price: Decimal | None
    currency: str | None
    rating: int | None
    available_stock: int | None
    number_of_reviews: int | None
    image_url: str | None
    source_url: str
    scraped_at: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary preserving ``None`` vs. ``0``."""
        return {
            "doc_id": self.doc_id,
            "book_id": self.book_id,
            "title": self.title,
            "category": self.category,
            "description": self.description,
            "price": str(self.price) if self.price is not None else None,
            "currency": self.currency,
            "rating": self.rating,
            "available_stock": self.available_stock,
            "number_of_reviews": self.number_of_reviews,
            "image_url": self.image_url,
            "source_url": self.source_url,
            "scraped_at": self.scraped_at,
        }

    def to_csv_row(self) -> tuple[str, ...]:
        """Return the 13-column CSV tuple mapping ``None`` -> ``""`` and ``0`` -> ``"0"``."""
        return (
            self.doc_id,
            self.book_id if self.book_id is not None else "",
            self.title if self.title is not None else "",
            self.category if self.category is not None else "",
            self.description if self.description is not None else "",
            str(self.price) if self.price is not None else "",
            self.currency if self.currency is not None else "",
            str(self.rating) if self.rating is not None else "",
            str(self.available_stock) if self.available_stock is not None else "",
            str(self.number_of_reviews) if self.number_of_reviews is not None else "",
            self.image_url if self.image_url is not None else "",
            self.source_url,
            self.scraped_at,
        )


@dataclass
class ExtractionStats:
    """Summary metrics and diagnostics for a classical extraction run."""

    total_manifest_entries: int = 0
    manifest_duplicates: int = 0
    manifest_invalid: int = 0
    records_extracted: int = 0
    complete_records: int = 0
    partial_records: int = 0
    failed_documents: int = 0
    field_errors: list[FieldError] = field(default_factory=list)
    document_errors: list[DocumentError] = field(default_factory=list)
    duplicate_upcs: dict[str, list[str]] = field(default_factory=dict)
    null_counts: dict[str, int] = field(default_factory=dict)
    output_csv: Path = DEFAULT_OUTPUT_CSV

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of extraction diagnostics."""
        return {
            "total_manifest_entries": self.total_manifest_entries,
            "manifest_duplicates": self.manifest_duplicates,
            "manifest_invalid": self.manifest_invalid,
            "records_extracted": self.records_extracted,
            "complete_records": self.complete_records,
            "partial_records": self.partial_records,
            "failed_documents": self.failed_documents,
            "field_errors": [asdict(err) for err in self.field_errors],
            "document_errors": [asdict(err) for err in self.document_errors],
            "duplicate_upcs": {upc: list(doc_ids) for upc, doc_ids in self.duplicate_upcs.items()},
            "null_counts": dict(self.null_counts),
            "output_csv": str(self.output_csv),
        }


def load_manifest(manifest_csv: Path) -> tuple[list[ManifestEntry], list[DocumentError], int]:
    """Load and validate ``urls.csv`` with BOM tolerance and symmetric conflict checks."""
    manifest_path = Path(manifest_csv)
    entries: list[ManifestEntry] = []
    invalid_errors: list[DocumentError] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_id: dict[str, str] = {}
    by_url: dict[str, str] = {}
    duplicates = 0

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = set(reader.fieldnames or [])
        missing = sorted(_REQUIRED_MANIFEST_COLUMNS - fieldnames)
        if missing:
            raise ValueError(f"Missing required manifest column(s): {', '.join(missing)}")

        for line_no, row in enumerate(reader, start=2):
            doc_id = (row.get("doc_id") or "").strip()
            source_url = (row.get("source_url") or "").strip()
            if not SAFE_DOC_ID_RE.fullmatch(doc_id) or not _is_valid_http_url(source_url):
                invalid_errors.append(
                    DocumentError(
                        doc_id=doc_id,
                        html_path=str(manifest_path),
                        error_type="InvalidManifestRow",
                        message=f"Line {line_no}: invalid doc_id {doc_id!r} or source_url {source_url!r}",
                    )
                )
                continue

            if (doc_id in by_id and by_id[doc_id] != source_url) or (
                source_url in by_url and by_url[source_url] != doc_id
            ):
                raise ValueError(
                    f"Line {line_no}: conflict between doc_id {doc_id!r} and source_url {source_url!r}"
                )

            by_id[doc_id] = source_url
            by_url[source_url] = doc_id

            pair = (doc_id, source_url)
            if pair in seen_pairs:
                duplicates += 1
                continue
            seen_pairs.add(pair)
            entries.append(ManifestEntry(doc_id=doc_id, source_url=source_url))

    return entries, invalid_errors, duplicates


def load_crawl_log_status(crawl_log_csv: Path) -> dict[str, dict[str, str]]:
    """Load optional ``crawl_log.csv`` keyed by ``doc_id``; warn and return ``{}`` on issues."""
    log_path = Path(crawl_log_csv)
    try:
        if not log_path.is_file():
            logger.warning("Optional crawl_log.csv not found at %s; continuing without it.", log_path)
            return {}
        if log_path.stat().st_size == 0:
            logger.warning("Optional crawl_log.csv at %s is empty (0 bytes); ignoring.", log_path)
            return {}

        statuses: dict[str, dict[str, str]] = {}
        with log_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = set(reader.fieldnames or [])
            missing = sorted(_REQUIRED_CRAWL_LOG_COLUMNS - fieldnames)
            if missing:
                logger.warning(
                    "Optional crawl_log.csv at %s missing column(s) %s; ignoring.",
                    log_path,
                    ", ".join(missing),
                )
                return {}
            for row in reader:
                doc_id = (row.get("doc_id") or "").strip()
                if not doc_id:
                    continue
                statuses[doc_id] = {
                    key: (val if val is not None else "")
                    for key, val in row.items()
                    if key is not None
                }
        return statuses
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        logger.warning("Unable to read optional crawl_log.csv at %s (%s); ignoring.", log_path, exc)
        return {}


def decode_html_bytes(raw_bytes: bytes) -> str:
    """Strictly decode raw HTML bytes as UTF-8 without lossy fallback."""
    return raw_bytes.decode("utf-8")


def normalize_whitespace(text: str) -> str:
    """Collapse arbitrary whitespace runs into single spaces and trim ends."""
    return " ".join(text.split())


def parse_price_and_currency(raw_text: str | None) -> tuple[Decimal | None, str | None]:
    """Parse monetary amount (Decimal >= 0, 2dp) and ISO currency independently."""
    if raw_text is None:
        return None, None
    cleaned = normalize_whitespace(raw_text)
    if not cleaned:
        return None, None

    total_symbol_count = sum(cleaned.count(sym) for sym in CURRENCY_SYMBOL_MAP)
    if total_symbol_count > 1:
        return None, None

    currency: str | None = None
    numeric_candidate = cleaned
    if total_symbol_count == 1:
        for sym, iso_code in CURRENCY_SYMBOL_MAP.items():
            if sym in cleaned:
                currency = iso_code
                numeric_candidate = cleaned.replace(sym, "").strip()
                break

    if not numeric_candidate:
        return None, currency

    if _PLAIN_DECIMAL_RE.fullmatch(numeric_candidate):
        decimal_str = numeric_candidate
    elif _THOUSANDS_DECIMAL_RE.fullmatch(numeric_candidate):
        decimal_str = numeric_candidate.replace(",", "")
    else:
        return None, currency

    try:
        amount = Decimal(decimal_str)
        if not amount.is_finite() or amount < 0:
            return None, currency
        quantized = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return None, currency

    return quantized, currency


def parse_rating(class_tokens: Sequence[str] | str | None) -> int | None:
    """Extract integer rating 1..5 iff exactly one rating class token is present."""
    if class_tokens is None:
        return None
    if isinstance(class_tokens, str):
        tokens = class_tokens.split()
    else:
        tokens = [part for tok in class_tokens for part in str(tok).split()]

    matched = [tok for tok in tokens if tok in RATING_MAP]
    if len(matched) != 1:
        return None
    return RATING_MAP[matched[0]]


def parse_available_stock(raw_text: str | None) -> int | None:
    """Parse available stock count >= 0 with deterministic contradiction/null rules."""
    if raw_text is None:
        return None
    cleaned = normalize_whitespace(raw_text)
    if not cleaned:
        return None

    has_out_of_stock = "out of stock" in cleaned.lower()
    match = _STOCK_AVAILABLE_RE.search(cleaned)
    if match is not None:
        count = int(match.group(1))
        if has_out_of_stock and count > 0:
            return None
        return count

    if has_out_of_stock:
        return 0
    return None


def parse_number_of_reviews(raw_text: str | None) -> int | None:
    """Parse strict ASCII non-negative integer review count."""
    if raw_text is None:
        return None
    stripped = raw_text.strip()
    if not _REVIEWS_INT_RE.fullmatch(stripped):
        return None
    return int(stripped)


def _extract_table_map(soup: BeautifulSoup) -> dict[str, str]:
    table_map: dict[str, str] = {}
    for row in soup.select("table.table.table-striped tr"):
        th = row.find("th")
        td = row.find("td")
        if th is None or td is None:
            continue
        key = normalize_whitespace(th.get_text())
        if key and key not in table_map:
            table_map[key] = td.get_text().strip()
    return table_map


def _is_description_boundary(sibling: Any) -> bool:
    tag_name = (getattr(sibling, "name", None) or "").lower()
    if not tag_name:
        return False
    raw_classes = sibling.get("class")
    if isinstance(raw_classes, str):
        class_tokens = set(raw_classes.split())
    elif isinstance(raw_classes, Sequence):
        class_tokens = {str(cls) for cls in raw_classes}
    else:
        class_tokens = set()

    if "sub-header" in class_tokens:
        return True
    if tag_name in _STRUCTURAL_BOUNDARY_TAGS:
        return True
    if tag_name == "ul" and "pager" in class_tokens:
        return True
    sibling_id = sibling.get("id")
    if isinstance(sibling_id, str) and sibling_id.strip():
        return True
    return False


def _extract_description(soup: BeautifulSoup, doc_id: str) -> tuple[str | None, FieldError | None]:
    marker = soup.select_one("#product_description")
    if marker is None:
        return None, None

    for sibling in marker.find_next_siblings():
        if _is_description_boundary(sibling):
            break
        if (getattr(sibling, "name", None) or "").lower() == "p":
            text = normalize_whitespace(sibling.get_text())
            if text:
                return text, None

    return None, FieldError(
        doc_id=doc_id,
        field="description",
        error_type="MissingField",
        message="#product_description present without non-empty <p> before structural boundary",
        raw_value=None,
    )


def _extract_image_url(
    soup: BeautifulSoup,
    *,
    doc_id: str,
    source_url: str,
) -> tuple[str | None, FieldError | None]:
    gallery = soup.select_one("#product_gallery")
    if gallery is None:
        return None, FieldError(
            doc_id=doc_id,
            field="image_url",
            error_type="MissingField",
            message="Missing #product_gallery container",
            raw_value=None,
        )

    selected_src: str | None = None
    for img in gallery.find_all("img"):
        raw_src = img.get("src")
        if not isinstance(raw_src, str):
            continue
        stripped = raw_src.strip()
        if not stripped or stripped.startswith("#"):
            continue
        selected_src = stripped
        break

    if selected_src is None:
        return None, FieldError(
            doc_id=doc_id,
            field="image_url",
            error_type="MissingField",
            message="No <img> with valid non-empty src inside #product_gallery",
            raw_value=None,
        )

    resolved = urljoin(source_url, selected_src)
    if not _is_valid_http_url(resolved):
        return None, FieldError(
            doc_id=doc_id,
            field="image_url",
            error_type="InvalidValue",
            message=f"Resolved image_url is not a valid HTTP/HTTPS URL: {resolved!r}",
            raw_value=selected_src,
        )
    return resolved, None


def extract_book_from_html(
    html: str,
    *,
    doc_id: str,
    source_url: str,
    scraped_at: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[BookRecord, list[FieldError]]:
    """Extract a 13-column ``BookRecord`` and per-field errors from raw HTML text."""
    if parser not in ALLOWED_PARSERS:
        raise ValueError(f"Unsupported parser {parser!r}; expected one of {sorted(ALLOWED_PARSERS)}")

    timestamp = (
        scraped_at
        if scraped_at is not None
        else _format_utc_timestamp(lambda: datetime.now(timezone.utc))
    )
    soup = BeautifulSoup(html, parser)
    table_map = _extract_table_map(soup)
    errors: list[FieldError] = []

    # 1. book_id (UPC)
    raw_upc = table_map.get("UPC")
    if raw_upc is None or not raw_upc.strip():
        book_id: str | None = None
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="book_id",
                error_type="MissingField" if raw_upc is None else "InvalidValue",
                message="Missing or empty UPC row in product information table",
                raw_value=raw_upc,
            )
        )
    else:
        book_id = raw_upc.strip()

    # 2. title
    title_el = soup.select_one("div.product_main h1")
    raw_title = normalize_whitespace(title_el.get_text()) if title_el is not None else None
    if not raw_title:
        title: str | None = None
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="title",
                error_type="MissingField" if title_el is None else "InvalidValue",
                message="Missing or empty div.product_main h1",
                raw_value=raw_title,
            )
        )
    else:
        title = raw_title

    # 3. category
    breadcrumb_anchors = soup.select("ul.breadcrumb li a")
    if len(breadcrumb_anchors) >= 3:
        raw_category = normalize_whitespace(breadcrumb_anchors[2].get_text())
        if raw_category:
            category: str | None = raw_category
        else:
            category = None
            errors.append(
                FieldError(
                    doc_id=doc_id,
                    field="category",
                    error_type="InvalidValue",
                    message="Breadcrumb category anchor at index 2 is empty",
                    raw_value=raw_category,
                )
            )
    else:
        category = None
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="category",
                error_type="MissingField",
                message=f"Expected >= 3 ul.breadcrumb li a links, found {len(breadcrumb_anchors)}",
                raw_value=None,
            )
        )

    # 4. description
    description, desc_err = _extract_description(soup, doc_id)
    if desc_err is not None:
        errors.append(desc_err)

    # 5. price & currency
    primary_price_raw = table_map.get("Price (incl. tax)")
    price: Decimal | None = None
    currency: str | None = None
    price_raw_for_error: str | None = primary_price_raw

    if primary_price_raw is not None:
        price, currency = parse_price_and_currency(primary_price_raw)

    if price is None or currency is None:
        fallback_price_el = soup.select_one("div.product_main p.price_color")
        fallback_price_raw = (
            normalize_whitespace(fallback_price_el.get_text())
            if fallback_price_el is not None
            else None
        )
        if fallback_price_raw is not None:
            fb_price, fb_currency = parse_price_and_currency(fallback_price_raw)
            if fb_price is not None and fb_currency is not None:
                price, currency = fb_price, fb_currency
                price_raw_for_error = fallback_price_raw
            else:
                if price is None and fb_price is not None:
                    price = fb_price
                if currency is None and fb_currency is not None:
                    currency = fb_currency
                if price_raw_for_error is None or not price_raw_for_error.strip():
                    price_raw_for_error = fallback_price_raw

    if price is None:
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="price",
                error_type="MissingField" if price_raw_for_error is None else "InvalidValue",
                message="Unable to parse valid non-negative price",
                raw_value=price_raw_for_error,
            )
        )
    if currency is None:
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="currency",
                error_type="MissingField" if price_raw_for_error is None else "InvalidValue",
                message="Unable to parse supported currency symbol",
                raw_value=price_raw_for_error,
            )
        )

    # 6. rating
    rating_el = soup.select_one("div.product_main p.star-rating")
    if rating_el is None:
        rating: int | None = None
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="rating",
                error_type="MissingField",
                message="Missing div.product_main p.star-rating",
                raw_value=None,
            )
        )
    else:
        raw_classes = rating_el.get("class")
        rating = parse_rating(raw_classes)
        if rating is None:
            if isinstance(raw_classes, str):
                raw_rating_str: str | None = raw_classes
            elif isinstance(raw_classes, Sequence):
                raw_rating_str = " ".join(str(tok) for tok in raw_classes)
            else:
                raw_rating_str = None
            errors.append(
                FieldError(
                    doc_id=doc_id,
                    field="rating",
                    error_type="InvalidValue",
                    message="Expected exactly one rating token in p.star-rating class",
                    raw_value=raw_rating_str,
                )
            )

    # 7. available_stock
    primary_avail_raw = table_map.get("Availability")
    available_stock = parse_available_stock(primary_avail_raw) if primary_avail_raw is not None else None
    avail_raw_for_error: str | None = primary_avail_raw

    if available_stock is None:
        fb_avail_el = soup.select_one("div.product_main p.instock.availability")
        fb_avail_raw = (
            normalize_whitespace(fb_avail_el.get_text()) if fb_avail_el is not None else None
        )
        if fb_avail_raw is not None:
            fb_stock = parse_available_stock(fb_avail_raw)
            if fb_stock is not None:
                available_stock = fb_stock
            elif avail_raw_for_error is None or not avail_raw_for_error.strip():
                avail_raw_for_error = fb_avail_raw

    if available_stock is None:
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="available_stock",
                error_type="MissingField" if avail_raw_for_error is None else "InvalidValue",
                message="Unable to parse available_stock",
                raw_value=avail_raw_for_error,
            )
        )

    # 8. number_of_reviews
    raw_reviews = table_map.get("Number of reviews")
    number_of_reviews = parse_number_of_reviews(raw_reviews)
    if number_of_reviews is None:
        errors.append(
            FieldError(
                doc_id=doc_id,
                field="number_of_reviews",
                error_type="MissingField" if raw_reviews is None else "InvalidValue",
                message="Unable to parse non-negative integer number_of_reviews",
                raw_value=raw_reviews,
            )
        )

    # 9. image_url
    image_url, image_err = _extract_image_url(soup, doc_id=doc_id, source_url=source_url)
    if image_err is not None:
        errors.append(image_err)

    record = BookRecord(
        doc_id=doc_id,
        book_id=book_id,
        title=title,
        category=category,
        description=description,
        price=price,
        currency=currency,
        rating=rating,
        available_stock=available_stock,
        number_of_reviews=number_of_reviews,
        image_url=image_url,
        source_url=source_url,
        scraped_at=timestamp,
    )
    return record, errors


def _write_books_csv(output_csv: Path, records: Sequence[BookRecord]) -> None:
    """Atomically write ``books_classical.csv`` in UTF-8 without BOM."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=output_csv.parent,
            prefix=".books_classical_",
            suffix=".csv.tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            writer = csv.writer(handle)
            writer.writerow(CSV_COLUMNS)
            for record in records:
                writer.writerow(record.to_csv_row())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, output_csv)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _write_report_json(report_json: Path, stats: ExtractionStats) -> None:
    """Atomically write ``ExtractionStats`` as UTF-8 JSON without BOM."""
    report_json.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=report_json.parent,
            prefix=".classical_report_",
            suffix=".json.tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(stats.to_dict(), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, report_json)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def extract_books(
    config: ClassicalScraperConfig | None = None,
    *,
    now_fn: Callable[[], datetime] | None = None,
) -> tuple[list[BookRecord], ExtractionStats]:
    """Run offline classical extraction across all manifest entries and emit CSV/stats."""
    cfg = config if config is not None else ClassicalScraperConfig()
    utc_now_fn: Callable[[], datetime] = (
        now_fn if now_fn is not None else (lambda: datetime.now(timezone.utc))
    )

    crawl_statuses: dict[str, dict[str, str]] = {}
    if cfg.crawl_log_csv is not None:
        crawl_statuses = load_crawl_log_status(cfg.crawl_log_csv)

    entries, manifest_errors, manifest_duplicates = load_manifest(cfg.manifest_csv)

    if len(entries) > 0:
        if not cfg.raw_dir.exists():
            raise FileNotFoundError(f"Raw HTML directory does not exist: {cfg.raw_dir}")
        if not cfg.raw_dir.is_dir():
            raise NotADirectoryError(f"Raw HTML path is not a directory: {cfg.raw_dir}")

    records: list[BookRecord] = []
    field_errors: list[FieldError] = []
    document_errors: list[DocumentError] = list(manifest_errors)
    failed_documents = 0
    complete_records = 0
    partial_records = 0
    upc_to_doc_ids: dict[str, list[str]] = {}
    null_counts: dict[str, int] = {col: 0 for col in CSV_COLUMNS}

    for entry in entries:
        html_path = cfg.raw_dir / f"{entry.doc_id}.html"
        crawl_info = crawl_statuses.get(entry.doc_id)
        crawl_note = (
            f" (crawl_log status={crawl_info.get('status')!r})"
            if crawl_info and crawl_info.get("status")
            else ""
        )

        if not html_path.exists():
            failed_documents += 1
            document_errors.append(
                DocumentError(
                    doc_id=entry.doc_id,
                    html_path=str(html_path),
                    error_type="MissingHTML",
                    message=f"Local HTML file not found: {html_path}{crawl_note}",
                )
            )
            continue

        if not html_path.is_file():
            failed_documents += 1
            document_errors.append(
                DocumentError(
                    doc_id=entry.doc_id,
                    html_path=str(html_path),
                    error_type="OSError",
                    message=f"Expected file at {html_path}, found non-file{crawl_note}",
                )
            )
            continue

        try:
            raw_bytes = html_path.read_bytes()
        except OSError as exc:
            failed_documents += 1
            document_errors.append(
                DocumentError(
                    doc_id=entry.doc_id,
                    html_path=str(html_path),
                    error_type=type(exc).__name__,
                    message=f"Failed reading {html_path}: {exc}{crawl_note}",
                )
            )
            continue

        if not raw_bytes.strip():
            failed_documents += 1
            document_errors.append(
                DocumentError(
                    doc_id=entry.doc_id,
                    html_path=str(html_path),
                    error_type="EmptyHTML",
                    message=f"HTML file is empty or whitespace-only: {html_path}{crawl_note}",
                )
            )
            continue

        try:
            html_text = decode_html_bytes(raw_bytes)
        except UnicodeDecodeError as exc:
            failed_documents += 1
            document_errors.append(
                DocumentError(
                    doc_id=entry.doc_id,
                    html_path=str(html_path),
                    error_type="UnicodeDecodeError",
                    message=f"Invalid UTF-8 bytes in {html_path}: {exc}",
                )
            )
            continue

        scraped_at = _format_utc_timestamp(utc_now_fn)
        record, doc_field_errors = extract_book_from_html(
            html_text,
            doc_id=entry.doc_id,
            source_url=entry.source_url,
            scraped_at=scraped_at,
            parser=cfg.parser,
        )
        records.append(record)
        field_errors.extend(doc_field_errors)

        row_dict = record.to_dict()
        has_null = False
        for col in CSV_COLUMNS:
            if row_dict[col] is None:
                null_counts[col] += 1
                has_null = True
        if has_null:
            partial_records += 1
        else:
            complete_records += 1

        if record.book_id is not None:
            upc_to_doc_ids.setdefault(record.book_id, []).append(record.doc_id)

    duplicate_upcs = {
        upc: doc_ids for upc, doc_ids in upc_to_doc_ids.items() if len(doc_ids) >= 2
    }
    if duplicate_upcs:
        logger.warning(
            "Detected %d duplicate UPC(s) across extracted books: %s",
            len(duplicate_upcs),
            sorted(duplicate_upcs),
        )

    stats = ExtractionStats(
        total_manifest_entries=len(entries),
        manifest_duplicates=manifest_duplicates,
        manifest_invalid=len(manifest_errors),
        records_extracted=len(records),
        complete_records=complete_records,
        partial_records=partial_records,
        failed_documents=failed_documents,
        field_errors=field_errors,
        document_errors=document_errors,
        duplicate_upcs=duplicate_upcs,
        null_counts=null_counts,
        output_csv=cfg.output_csv,
    )

    if stats.total_manifest_entries == 0 or stats.records_extracted > 0:
        _write_books_csv(cfg.output_csv, records)

    if cfg.report_json is not None:
        _write_report_json(cfg.report_json, stats)

    return records, stats


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``python -m src.classical_scraper``."""
    parser = argparse.ArgumentParser(
        prog="python -m src.classical_scraper",
        description="Offline classical HTML extractor for local books.toscrape.com pages (M3).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_CSV,
        help=f"Path to urls.csv manifest (default: {DEFAULT_MANIFEST_CSV})",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DEFAULT_RAW_DIR,
        help=f"Directory containing <doc_id>.html files (default: {DEFAULT_RAW_DIR})",
    )
    parser.add_argument(
        "--output-csv",
        type=Path,
        default=DEFAULT_OUTPUT_CSV,
        help=f"Output CSV path (default: {DEFAULT_OUTPUT_CSV})",
    )
    parser.add_argument(
        "--crawl-log",
        type=Path,
        default=DEFAULT_CRAWL_LOG_CSV,
        help=f"Optional M2 crawl_log.csv path (default: {DEFAULT_CRAWL_LOG_CSV})",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional path to persist JSON extraction stats report",
    )
    parser.add_argument(
        "--parser",
        choices=sorted(ALLOWED_PARSERS),
        default=DEFAULT_PARSER,
        help=f"BeautifulSoup HTML parser backend (default: {DEFAULT_PARSER})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 on success and 1 on fatal or total-failure runs."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        config = ClassicalScraperConfig(
            manifest_csv=args.manifest,
            raw_dir=args.raw_dir,
            output_csv=args.output_csv,
            crawl_log_csv=args.crawl_log,
            report_json=args.report_json,
            parser=args.parser,
        )
        _, stats = extract_books(config)
    except (OSError, ValueError, UnicodeDecodeError, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(stats.to_dict(), indent=2, ensure_ascii=False))
    if stats.total_manifest_entries > 0 and stats.records_extracted == 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
