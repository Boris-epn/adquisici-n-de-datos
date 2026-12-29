"""Offline black-box acceptance and regression tests for M3 (src/classical_scraper.py).

All tests run 100% offline using local fixtures under tests/fixtures/m3/ and tmp_path,
without performing any HTTP requests or image downloads.
"""

from __future__ import annotations

import csv
import json
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
import requests

from src.classical_scraper import (
    CSV_COLUMNS,
    CURRENCY_SYMBOL_MAP,
    DEFAULT_CRAWL_LOG_CSV,
    DEFAULT_MANIFEST_CSV,
    DEFAULT_OUTPUT_CSV,
    DEFAULT_PARSER,
    DEFAULT_RAW_DIR,
    RATING_MAP,
    SAFE_DOC_ID_RE,
    BookRecord,
    ClassicalScraperConfig,
    DocumentError,
    ExtractionStats,
    FieldError,
    ManifestEntry,
    build_arg_parser,
    decode_html_bytes,
    extract_book_from_html,
    extract_books,
    load_crawl_log_status,
    load_manifest,
    main,
    normalize_whitespace,
    parse_available_stock,
    parse_number_of_reviews,
    parse_price_and_currency,
    parse_rating,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "m3"
EXPECTED_COLUMNS: tuple[str, ...] = (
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


def _fixture_bytes(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


def _fixture_text(name: str) -> str:
    return decode_html_bytes(_fixture_bytes(name))


def _write_manifest(
    path: Path,
    rows: list[list[str]],
    *,
    header: list[str] | None = None,
    encoding: str = "utf-8",
) -> Path:
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header if header is not None else ["doc_id", "source_url", "catalogue_url", "discovered_at"])
        writer.writerows(rows)
    return path


def _fixed_now() -> datetime:
    return datetime(2026, 12, 29, 6, 30, 0, tzinfo=timezone.utc)


def _make_html(
    *,
    title: str = "Sample Book",
    category: str | None = "Travel",
    description_block: str = '<div id="product_description" class="sub-header"><h2>Product Description</h2></div><p>Literal description.</p>',
    upc: str | None = "abc123",
    price_table: str | None = "£10.50",
    price_header: str | None = "£10.50",
    availability_table: str | None = "In stock (3 available)",
    availability_header: str | None = "In stock (3 available)",
    reviews_table: str | None = "0",
    star_classes: str = "star-rating Four",
    gallery_imgs: str = '<img src="../../media/cache/aa/bb/cover.jpg" alt="Cover" />',
) -> str:
    cat_li = f'<li><a href="../cat/index.html">{category}</a></li>' if category is not None else ""
    header_price = f'<p class="price_color">{price_header}</p>' if price_header is not None else ""
    header_avail = (
        f'<p class="instock availability">{availability_header}</p>'
        if availability_header is not None
        else ""
    )
    rows: list[str] = []
    if upc is not None:
        rows.append(f"<tr><th>UPC</th><td>{upc}</td></tr>")
    if price_table is not None:
        rows.append(f"<tr><th>Price (incl. tax)</th><td>{price_table}</td></tr>")
    if availability_table is not None:
        rows.append(f"<tr><th>Availability</th><td>{availability_table}</td></tr>")
    if reviews_table is not None:
        rows.append(f"<tr><th>Number of reviews</th><td>{reviews_table}</td></tr>")

    return (
        "<!DOCTYPE html><html><body>"
        f'<ul class="breadcrumb"><li><a href="../../index.html">Home</a></li>'
        f'<li><a href="../books/index.html">Books</a></li>{cat_li}<li class="active">{title}</li></ul>'
        f'<div id="product_gallery">{gallery_imgs}</div>'
        f'<div class="col-sm-6 product_main"><h1>{title}</h1>{header_price}{header_avail}'
        f'<p class="{star_classes}"></p></div>'
        f"{description_block}"
        f'<table class="table table-striped">{"".join(rows)}</table>'
        "</body></html>"
    )


# ---------------------------------------------------------------------------
# 1. Constants, config validation, and serialization contracts
# ---------------------------------------------------------------------------


def test_public_constants_and_csv_column_order() -> None:
    assert CSV_COLUMNS == EXPECTED_COLUMNS
    assert len(CSV_COLUMNS) == 13
    assert DEFAULT_PARSER == "lxml"
    assert DEFAULT_MANIFEST_CSV == Path("data/processed/urls.csv")
    assert DEFAULT_RAW_DIR == Path("data/raw/books")
    assert DEFAULT_CRAWL_LOG_CSV == Path("data/processed/crawl_log.csv")
    assert DEFAULT_OUTPUT_CSV == Path("data/processed/books_classical.csv")
    assert RATING_MAP == {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
    assert CURRENCY_SYMBOL_MAP["£"] == "GBP"
    assert CURRENCY_SYMBOL_MAP["$"] == "USD"
    assert CURRENCY_SYMBOL_MAP["€"] == "EUR"
    assert SAFE_DOC_ID_RE.match("8496bf8dba16cd78")
    assert not SAFE_DOC_ID_RE.match("../escape")


@pytest.mark.parametrize("parser", ["lxml", "html.parser"])
def test_config_accepts_supported_parsers(parser: str) -> None:
    cfg = ClassicalScraperConfig(parser=parser)
    assert cfg.parser == parser


@pytest.mark.parametrize("bad_parser", ["", "html5lib", "xml", "bs4"])
def test_config_rejects_invalid_parser(bad_parser: str) -> None:
    with pytest.raises(ValueError):
        ClassicalScraperConfig(parser=bad_parser)


def test_book_record_null_vs_zero_json_and_csv_serialization() -> None:
    record = BookRecord(
        doc_id="doc1",
        book_id="00123",
        title="Test Book",
        category="Poetry",
        description=None,
        price=Decimal("26.08"),
        currency="GBP",
        rating=5,
        available_stock=0,
        number_of_reviews=0,
        image_url="https://books.toscrape.com/media/cache/test.jpg",
        source_url="https://books.toscrape.com/catalogue/test_1/index.html",
        scraped_at="2026-12-29T06:30:00+00:00",
    )
    as_dict = record.to_dict()
    assert as_dict["description"] is None
    assert as_dict["available_stock"] == 0
    assert as_dict["number_of_reviews"] == 0
    assert as_dict["price"] == "26.08"

    dumped = json.dumps(as_dict)
    reloaded = json.loads(dumped)
    assert reloaded["description"] is None
    assert reloaded["available_stock"] == 0
    assert reloaded["number_of_reviews"] == 0
    assert reloaded["price"] == "26.08"

    csv_row = record.to_csv_row()
    assert csv_row == (
        "doc1",
        "00123",
        "Test Book",
        "Poetry",
        "",
        "26.08",
        "GBP",
        "5",
        "0",
        "0",
        "https://books.toscrape.com/media/cache/test.jpg",
        "https://books.toscrape.com/catalogue/test_1/index.html",
        "2026-12-29T06:30:00+00:00",
    )


# ---------------------------------------------------------------------------
# 2. Decoding, whitespace, and field-level parser unit tests
# ---------------------------------------------------------------------------


def test_decode_html_bytes_utf8_no_mojibake_and_rejects_invalid_bytes() -> None:
    raw = "<html><body><p>£29.69 — café “quote”</p></body></html>".encode("utf-8")
    decoded = decode_html_bytes(raw)
    assert "£29.69" in decoded
    assert "Â£" not in decoded
    assert "“quote”" in decoded

    with pytest.raises(UnicodeDecodeError):
        decode_html_bytes(b"<html><body>\xff\xfe\x80</body></html>")


def test_normalize_whitespace() -> None:
    assert normalize_whitespace("  Hello \n\t  world   ! \r\n ") == "Hello world !"


@pytest.mark.parametrize(
    ("raw_text", "expected_price", "expected_currency"),
    [
        ("£51.77", Decimal("51.77"), "GBP"),
        ("£ 26.08", Decimal("26.08"), "GBP"),
        ("$19.99", Decimal("19.99"), "USD"),
        ("€12.50", Decimal("12.50"), "EUR"),
        ("£1,234.56", Decimal("1234.56"), "GBP"),
        ("£0.00", Decimal("0.00"), "GBP"),
        ("26.08", Decimal("26.08"), None),
        ("£26,08", None, "GBP"),
        ("£abc", None, "GBP"),
        ("£-5.00", None, "GBP"),
        ("£NaN", None, "GBP"),
        ("£Infinity", None, "GBP"),
        ("", None, None),
        ("   ", None, None),
        (None, None, None),
    ],
)
def test_parse_price_and_currency(
    raw_text: str | None,
    expected_price: Decimal | None,
    expected_currency: str | None,
) -> None:
    price, currency = parse_price_and_currency(raw_text)
    assert price == expected_price
    assert currency == expected_currency


@pytest.mark.parametrize(
    ("tokens", "expected"),
    [
        (["star-rating", "One"], 1),
        (["Two", "star-rating"], 2),
        ("star-rating Three", 3),
        (["star-rating", "Four"], 4),
        (["star-rating", "Five"], 5),
        (["star-rating", "One", "Two"], None),
        ("star-rating One Five", None),
        (["star-rating"], None),
        ("", None),
        (None, None),
    ],
)
def test_parse_rating(tokens: list[str] | str | None, expected: int | None) -> None:
    assert parse_rating(tokens) == expected


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("In stock (22 available)", 22),
        ("In stock (0 available)", 0),
        ("Out of stock (0 available)", 0),
        ("Out of stock", 0),
        ("OUT OF STOCK", 0),
        ("Out of stock (5 available)", None),
        ("In stock", None),
        ("Available", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_available_stock(raw_text: str | None, expected: int | None) -> None:
    assert parse_available_stock(raw_text) == expected


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("0", 0),
        ("  0  ", 0),
        ("42", 42),
        ("-1", None),
        ("0 reviews", None),
        ("1.5", None),
        ("٥", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_number_of_reviews(raw_text: str | None, expected: int | None) -> None:
    assert parse_number_of_reviews(raw_text) == expected


# ---------------------------------------------------------------------------
# 3. Fixture-based HTML extraction & edge-case tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("parser", ["lxml", "html.parser"])
def test_extract_full_utf8_fixture_no_tbody_and_parser_parity(parser: str) -> None:
    html = _fixture_text("book_full_utf8.html")
    source_url = "https://books.toscrape.com/catalogue/forever-and-forever_894/index.html"
    record, errors = extract_book_from_html(
        html,
        doc_id="9beb_doc",
        source_url=source_url,
        scraped_at="2026-12-29T06:30:00+00:00",
        parser=parser,
    )
    assert errors == []
    assert record.doc_id == "9beb_doc"
    assert record.book_id == "9beb96a2300109d7"
    assert record.title == "Forever and Forever: The Courtship of Henry Longfellow & Fanny Appleton"
    assert record.category == "Historical Fiction"
    assert record.description == "A Proper Historical Romance—with Camille’s “café” spirit & smart quotes. ...more"
    assert record.price == Decimal("29.69")
    assert record.currency == "GBP"
    assert record.rating == 3
    assert record.available_stock == 16
    assert record.number_of_reviews == 0
    assert record.image_url == "https://books.toscrape.com/media/cache/f9/9e/f99e760b894d10c6e5ed578618918367.jpg"
    assert record.source_url == source_url
    assert record.scraped_at == "2026-12-29T06:30:00+00:00"


def test_extract_no_description_is_null_without_field_error_and_zero_stock() -> None:
    html = _fixture_text("book_no_description_zero_stock.html")
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_nodesc",
        source_url="https://books.toscrape.com/catalogue/collector-edition_2/index.html",
    )
    assert errors == []
    assert record.description is None
    assert record.book_id == "0012345678901234"
    assert isinstance(record.book_id, str)
    assert record.title == "Collector Edition: Leading Zeros & High Price"
    assert record.price == Decimal("1234.56")
    assert record.currency == "GBP"
    assert record.rating == 5
    assert record.available_stock == 0
    assert record.number_of_reviews == 12


def test_extract_inline_tags_literal_preservation_and_out_of_stock() -> None:
    html = _fixture_text("book_inline_tags_and_out_of_stock.html")
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_inline",
        source_url="https://books.toscrape.com/catalogue/inline-poem_3/index.html",
    )
    assert errors == []
    assert record.description == (
        "First sentence repeated. First sentence repeated. "
        "Contains emphasized words, bold text, and a link."
    )
    assert "<" not in record.description and ">" not in record.description
    assert record.price == Decimal("19.50")
    assert record.currency == "USD"
    assert record.available_stock == 0
    assert record.number_of_reviews == 0
    assert record.image_url == "https://cdn.example.com/covers/inline-poem.jpg"


def test_extract_partial_edge_cases_and_boundaries() -> None:
    html = _fixture_text("book_partial_edge_cases.html")
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_partial",
        source_url="https://books.toscrape.com/catalogue/partial-book_5/index.html",
    )
    assert record.title == "Partial Book"
    assert record.book_id is None
    assert record.category is None
    assert record.description is None
    # Price (incl. tax) has "£26,08" (invalid amount) -> falls back to p.price_color "€18.40"
    assert record.price == Decimal("18.40")
    assert record.currency == "EUR"
    assert record.rating is None
    assert record.available_stock is None
    assert record.number_of_reviews is None
    assert record.image_url is None

    error_fields = {err.field for err in errors}
    assert {"book_id", "category", "description", "rating", "available_stock", "number_of_reviews", "image_url"} <= error_fields


@pytest.mark.parametrize(
    "boundary_html",
    [
        '<div id="product_description"></div><table class="table"></table><p>After table</p>',
        '<div id="product_description"></div><section><p>In section</p></section><p>After section</p>',
        '<div id="product_description"></div><article><p>In article</p></article>',
        '<div id="product_description"></div><footer><p>In footer</p></footer>',
        '<div id="product_description"></div><h6>Sub</h6><p>After heading</p>',
        '<div id="product_description"></div><ul class="pager"><li>1</li></ul><p>After pager</p>',
        '<div id="product_description"></div><div id="other_block"></div><p>After other id</p>',
    ],
)
def test_description_stops_at_structural_boundaries(boundary_html: str) -> None:
    html = _make_html(description_block=boundary_html)
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_bound",
        source_url="https://books.toscrape.com/catalogue/b_1/index.html",
    )
    assert record.description is None
    assert any(err.field == "description" for err in errors)


def test_price_invalid_without_valid_fallback_records_field_error() -> None:
    html = _make_html(price_table="£26,08", price_header="£26,08")
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_badprice",
        source_url="https://books.toscrape.com/catalogue/p_1/index.html",
    )
    assert record.price is None
    assert record.currency == "GBP"
    assert any(err.field == "price" for err in errors)


def test_availability_fallback_from_header_when_table_row_missing() -> None:
    html = _make_html(availability_table=None, availability_header="In stock (7 available)")
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_avail_fb",
        source_url="https://books.toscrape.com/catalogue/a_1/index.html",
    )
    assert errors == []
    assert record.available_stock == 7


@pytest.mark.parametrize("bad_src", ["", "   ", "#", "javascript:alert(1)", "data:image/png;base64,AAAA"])
def test_image_url_rejects_invalid_and_unsafe_sources(bad_src: str) -> None:
    html = _make_html(gallery_imgs=f'<img src="{bad_src}" alt="bad" />')
    record, errors = extract_book_from_html(
        html,
        doc_id="doc_img",
        source_url="https://books.toscrape.com/catalogue/i_1/index.html",
    )
    assert record.image_url is None
    assert any(err.field == "image_url" for err in errors)


# ---------------------------------------------------------------------------
# 4. Manifest, crawl_log, batch extraction, and error handling
# ---------------------------------------------------------------------------


def test_load_manifest_bom_dedup_and_invalid_rows(tmp_path: Path) -> None:
    manifest = _write_manifest(
        tmp_path / "urls.csv",
        [
            ["doc_1", "https://books.toscrape.com/catalogue/b1/index.html", "", ""],
            ["doc_1", "https://books.toscrape.com/catalogue/b1/index.html", "", ""],  # exact duplicate
            ["../escape", "https://books.toscrape.com/catalogue/bad/index.html", "", ""],  # path traversal
            ["doc_2", "ftp://books.toscrape.com/catalogue/b2/index.html", "", ""],  # invalid scheme
            ["doc_3", "https://books.toscrape.com/catalogue/b3/index.html", "", ""],
        ],
        encoding="utf-8-sig",
    )
    entries, errors, dup_count = load_manifest(manifest)
    assert [e.doc_id for e in entries] == ["doc_1", "doc_3"]
    assert dup_count == 1
    assert len(errors) == 2


@pytest.mark.parametrize(
    "rows",
    [
        [
            ["doc_1", "https://books.toscrape.com/catalogue/a/index.html", "", ""],
            ["doc_1", "https://books.toscrape.com/catalogue/b/index.html", "", ""],
        ],
        [
            ["doc_1", "https://books.toscrape.com/catalogue/a/index.html", "", ""],
            ["doc_2", "https://books.toscrape.com/catalogue/a/index.html", "", ""],
        ],
    ],
)
def test_load_manifest_symmetric_conflict_raises_value_error(tmp_path: Path, rows: list[list[str]]) -> None:
    manifest = _write_manifest(tmp_path / "urls.csv", rows)
    with pytest.raises(ValueError):
        load_manifest(manifest)


def test_load_manifest_missing_file_columns_and_bad_utf8(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_manifest(tmp_path / "missing.csv")

    bad_cols = _write_manifest(tmp_path / "bad_cols.csv", [["a", "b"]], header=["doc_id", "wrong_col"])
    with pytest.raises(ValueError):
        load_manifest(bad_cols)

    bad_utf8 = tmp_path / "bad_utf8.csv"
    bad_utf8.write_bytes(b"doc_id,source_url\n\xff\xfe,https://books.toscrape.com/\n")
    with pytest.raises(UnicodeDecodeError):
        load_manifest(bad_utf8)


@pytest.mark.parametrize(
    "setup_kind",
    ["absent", "empty", "missing_cols", "bad_utf8"],
)
def test_load_crawl_log_status_is_resilient(tmp_path: Path, setup_kind: str) -> None:
    log_path = tmp_path / "crawl_log.csv"
    if setup_kind == "empty":
        log_path.write_bytes(b"")
    elif setup_kind == "missing_cols":
        log_path.write_text("foo,bar\n1,2\n", encoding="utf-8")
    elif setup_kind == "bad_utf8":
        log_path.write_bytes(b"doc_id,status\n\xff,downloaded\n")

    result = load_crawl_log_status(log_path)
    assert result == {}


def test_load_crawl_log_status_bom_and_latest_row(tmp_path: Path) -> None:
    log_path = tmp_path / "crawl_log.csv"
    log_path.write_text(
        "doc_id,source_url,status\n"
        "doc_1,https://books.toscrape.com/1,failed\n"
        "doc_1,https://books.toscrape.com/1,downloaded\n",
        encoding="utf-8-sig",
    )
    status = load_crawl_log_status(log_path)
    assert status["doc_1"]["status"] == "downloaded"


def test_extract_books_end_to_end_utf8_no_bom_dup_upcs_orphans_and_bad_docs(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    # Valid fixtures
    (raw_dir / "book_full_utf8.html").write_bytes(_fixture_bytes("book_full_utf8.html"))
    (raw_dir / "book_no_description_zero_stock.html").write_bytes(
        _fixture_bytes("book_no_description_zero_stock.html")
    )
    (raw_dir / "book_duplicate_upc.html").write_bytes(_fixture_bytes("book_duplicate_upc.html"))
    (raw_dir / "book_partial_edge_cases.html").write_bytes(_fixture_bytes("book_partial_edge_cases.html"))
    # Empty HTML, non-UTF-8 HTML, and an orphan HTML not in manifest
    (raw_dir / "book_empty.html").write_bytes(b"   \n\t ")
    (raw_dir / "book_bad_utf8.html").write_bytes(b"<html><body>\xff\xfe</body></html>")
    (raw_dir / "orphan_ignored.html").write_bytes(_fixture_bytes("book_inline_tags_and_out_of_stock.html"))

    manifest = _write_manifest(
        tmp_path / "urls.csv",
        [
            ["book_full_utf8", "https://books.toscrape.com/catalogue/forever-and-forever_894/index.html", "", ""],
            ["book_no_description_zero_stock", "https://books.toscrape.com/catalogue/collector-edition_2/index.html", "", ""],
            ["book_duplicate_upc", "https://books.toscrape.com/catalogue/duplicate-upc_4/index.html", "", ""],
            ["book_partial_edge_cases", "https://books.toscrape.com/catalogue/partial-book_5/index.html", "", ""],
            ["book_missing", "https://books.toscrape.com/catalogue/missing_6/index.html", "", ""],
            ["book_empty", "https://books.toscrape.com/catalogue/empty_7/index.html", "", ""],
            ["book_bad_utf8", "https://books.toscrape.com/catalogue/bad-utf8_8/index.html", "", ""],
        ],
        encoding="utf-8-sig",
    )

    output_csv = tmp_path / "out" / "books_classical.csv"
    cfg = ClassicalScraperConfig(
        manifest_csv=manifest,
        raw_dir=raw_dir,
        output_csv=output_csv,
        crawl_log_csv=FIXTURES_DIR / "crawl_log_sample.csv",
    )
    records, stats = extract_books(cfg, now_fn=_fixed_now)

    assert len(records) == 4
    assert stats.total_manifest_entries == 7
    assert stats.records_extracted == 4
    assert stats.complete_records == 2  # book_full_utf8, book_duplicate_upc
    assert stats.partial_records == 2  # book_no_description_zero_stock (description=None), book_partial_edge_cases
    assert stats.failed_documents == 3  # missing, empty, bad_utf8
    assert stats.duplicate_upcs == {"9beb96a2300109d7": ["book_full_utf8", "book_duplicate_upc"]}
    assert "orphan_ignored" not in {r.doc_id for r in records}

    # Verify CSV format: UTF-8 without BOM, canonical 13 columns, no doc_id duplicates, "" vs "0"
    raw_csv_bytes = output_csv.read_bytes()
    assert not raw_csv_bytes.startswith(b"\xef\xbb\xbf")
    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == EXPECTED_COLUMNS
        csv_rows = list(reader)

    assert len(csv_rows) == 4
    doc_ids = [row["doc_id"] for row in csv_rows]
    assert len(doc_ids) == len(set(doc_ids))

    by_id = {row["doc_id"]: row for row in csv_rows}
    assert by_id["book_full_utf8"]["number_of_reviews"] == "0"
    assert by_id["book_no_description_zero_stock"]["description"] == ""
    assert by_id["book_no_description_zero_stock"]["available_stock"] == "0"
    assert by_id["book_no_description_zero_stock"]["book_id"] == "0012345678901234"
    # Both duplicate UPC rows must be kept
    assert by_id["book_full_utf8"]["book_id"] == "9beb96a2300109d7"
    assert by_id["book_duplicate_upc"]["book_id"] == "9beb96a2300109d7"


def test_missing_raw_dir_fails_fast_and_preserves_existing_output(tmp_path: Path) -> None:
    manifest = _write_manifest(
        tmp_path / "urls.csv",
        [["doc_1", "https://books.toscrape.com/catalogue/b1/index.html", "", ""]],
    )
    output_csv = tmp_path / "books_classical.csv"
    output_csv.write_text("existing-sentinel\n", encoding="utf-8")

    cfg = ClassicalScraperConfig(
        manifest_csv=manifest,
        raw_dir=tmp_path / "nonexistent_raw",
        output_csv=output_csv,
        crawl_log_csv=None,
    )
    with pytest.raises(FileNotFoundError):
        extract_books(cfg)
    assert output_csv.read_text(encoding="utf-8") == "existing-sentinel\n"


def test_total_failure_preserves_existing_output_and_cli_exits_1(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    manifest = _write_manifest(
        tmp_path / "urls.csv",
        [["doc_missing", "https://books.toscrape.com/catalogue/b1/index.html", "", ""]],
    )
    output_csv = tmp_path / "books_classical.csv"
    output_csv.write_text("preserve-me\n", encoding="utf-8")

    exit_code = main(
        [
            "--manifest",
            str(manifest),
            "--raw-dir",
            str(raw_dir),
            "--output-csv",
            str(output_csv),
        ]
    )
    assert exit_code == 1
    assert output_csv.read_text(encoding="utf-8") == "preserve-me\n"


def test_empty_valid_manifest_writes_header_only_csv_and_exits_0(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path / "urls.csv", [])
    output_csv = tmp_path / "books_classical.csv"
    raw_dir = tmp_path / "raw"
    # Even if raw_dir doesn't exist, 0 manifest entries writes header-only CSV and exits 0
    exit_code = main(
        [
            "--manifest",
            str(manifest),
            "--raw-dir",
            str(raw_dir),
            "--output-csv",
            str(output_csv),
        ]
    )
    assert exit_code == 0
    lines = output_csv.read_text(encoding="utf-8").splitlines()
    assert lines == [",".join(EXPECTED_COLUMNS)]


# ---------------------------------------------------------------------------
# 5. CLI, --report-json, and zero-network enforcement
# ---------------------------------------------------------------------------


def test_cli_report_json_and_zero_network_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _forbid_network(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("Network call attempted during offline M3 execution")

    monkeypatch.setattr(requests, "get", _forbid_network)
    monkeypatch.setattr(requests.Session, "request", _forbid_network)
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)

    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "book_full_utf8.html").write_bytes(_fixture_bytes("book_full_utf8.html"))
    manifest = _write_manifest(
        tmp_path / "urls.csv",
        [["book_full_utf8", "https://books.toscrape.com/catalogue/forever-and-forever_894/index.html", "", ""]],
    )
    output_csv = tmp_path / "books_classical.csv"
    report_json = tmp_path / "report.json"

    parser = build_arg_parser()
    parsed = parser.parse_args(["--manifest", str(manifest), "--raw-dir", str(raw_dir)])
    assert parsed.manifest == manifest

    exit_code = main(
        [
            "--manifest",
            str(manifest),
            "--raw-dir",
            str(raw_dir),
            "--output-csv",
            str(output_csv),
            "--report-json",
            str(report_json),
            "--parser",
            "lxml",
        ]
    )
    assert exit_code == 0

    stdout_payload = json.loads(capsys.readouterr().out)
    file_payload = json.loads(report_json.read_text(encoding="utf-8"))
    assert stdout_payload == file_payload
    assert file_payload["records_extracted"] == 1
    assert file_payload["complete_records"] == 1
    assert file_payload["failed_documents"] == 0
    assert file_payload["duplicate_upcs"] == {}
