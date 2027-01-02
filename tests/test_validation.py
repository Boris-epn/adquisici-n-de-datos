"""Offline black-box acceptance and regression tests for M5 (src/validation.py).

All tests run 100% offline using synthetic fixtures under tests/fixtures/m5/
and tmp_path, plus mocks — zero network requests, zero real LLM API calls,
and zero dependency on gitignored data/raw/ or data/processed/books_classical.csv.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urljoin

import pytest
import requests

import src.validation as validation_mod
from src.validation import (
    EVALUATED_FIELDS,
    ValidationConfig,
    build_arg_parser,
    build_robustness_variants,
    compare_field_values,
    evaluate_extraction,
    main,
    measure_classical_runtime,
    run_validation,
    select_robustness_sample,
    verify_gold_validity_in_html,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "m5"
HTML_TEMPLATE_PATH = FIXTURES_DIR / "synthetic_book.html"

RATING_WORDS: dict[int, str] = {
    1: "One",
    2: "Two",
    3: "Three",
    4: "Four",
    5: "Five",
}

SYNTHETIC_BOOKS: tuple[dict[str, Any], ...] = (
    {
        "doc_id": "d01_art",
        "book_id": "0001000000000001",
        "title": "Synthetic Art History",
        "category": "Art",
        "description": "An illustrated guide to classical painting.",
        "price": "36.50",
        "llm_price": "36.5",
        "currency": "GBP",
        "rating": 4,
        "available_stock": 12,
        "number_of_reviews": 0,
        "rel_image_url": "../../media/cache/01/01/art_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-art-history_1/index.html",
    },
    {
        "doc_id": "d02_bio",
        "book_id": "0002000000000002",
        "title": "Synthetic Biography",
        "category": "Biography",
        "description": "Life stories from the nineteenth century.",
        "price": "22.60",
        "llm_price": "22.6",
        "currency": "GBP",
        "rating": 5,
        "available_stock": 7,
        "number_of_reviews": 3,
        "rel_image_url": "../../media/cache/02/02/bio_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-biography_2/index.html",
    },
    {
        "doc_id": "d03_classics",
        "book_id": "0003000000000003",
        "title": "Synthetic Classics",
        "category": "Classics",
        "description": "Ancient texts revisited.",
        "price": "18.25",
        "llm_price": "18.25",
        "currency": "GBP",
        "rating": 3,
        "available_stock": 0,
        "number_of_reviews": 1,
        "rel_image_url": "../../media/cache/03/03/classics_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-classics_3/index.html",
    },
    {
        "doc_id": "d04_fantasy",
        "book_id": "0004000000000004",
        "title": "Synthetic Fantasy",
        "category": "Fantasy",
        "description": "Dragons and kingdoms across the sea.",
        "price": "41.00",
        "llm_price": "41.00",
        "currency": "GBP",
        "rating": 5,
        "available_stock": 9,
        "number_of_reviews": 0,
        "rel_image_url": "../../media/cache/04/04/fantasy_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-fantasy_4/index.html",
    },
    {
        "doc_id": "d05_fiction",
        "book_id": "0005000000000005",
        "title": "Synthetic Fiction",
        "category": "Fiction",
        "description": "Modern short stories and essays.",
        "price": "15.75",
        "llm_price": "15.75",
        "currency": "GBP",
        "rating": 2,
        "available_stock": 4,
        "number_of_reviews": 2,
        "rel_image_url": "../../media/cache/05/05/fiction_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-fiction_5/index.html",
    },
    {
        "doc_id": "d06_history",
        "book_id": "0006000000000006",
        "title": "Synthetic History",
        "category": "History",
        "description": "Chronicles of trade routes.",
        "price": "30.80",
        "llm_price": "30.8",
        "currency": "GBP",
        "rating": 4,
        "available_stock": 14,
        "number_of_reviews": 0,
        "rel_image_url": "../../media/cache/06/06/history_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-history_6/index.html",
    },
    {
        "doc_id": "d07_mystery",
        "book_id": "0007000000000007",
        "title": "Synthetic Mystery",
        "category": "Mystery",
        "description": "A locked room puzzle in winter.",
        "price": "27.10",
        "llm_price": "27.10",
        "currency": "GBP",
        "rating": 1,
        "available_stock": 2,
        "number_of_reviews": 5,
        "rel_image_url": "../../media/cache/07/07/mystery_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-mystery_7/index.html",
    },
    {
        "doc_id": "d08_poetry",
        "book_id": "0008000000000008",
        "title": "Synthetic Poetry",
        "category": "Poetry",
        "description": "Selected verses from coastal towns.",
        "price": "12.99",
        "llm_price": "12.99",
        "currency": "GBP",
        "rating": 4,
        "available_stock": 8,
        "number_of_reviews": 0,
        "rel_image_url": "../../media/cache/08/08/poetry_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-poetry_8/index.html",
    },
    {
        "doc_id": "d09_science",
        "book_id": "0009000000000009",
        "title": "Synthetic Science",
        "category": "Science",
        "description": "Foundations of observational astronomy.",
        "price": "49.50",
        "llm_price": "49.50",
        "currency": "GBP",
        "rating": 5,
        "available_stock": 6,
        "number_of_reviews": 4,
        "rel_image_url": "../../media/cache/09/09/science_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-science_9/index.html",
    },
    {
        "doc_id": "d10_travel",
        "book_id": "0010000000000010",
        "title": "Synthetic Travel",
        "category": "Travel",
        "description": "Notes from mountain railways.",
        "price": "24.00",
        "llm_price": "24.00",
        "currency": "GBP",
        "rating": 3,
        "available_stock": 11,
        "number_of_reviews": 0,
        "rel_image_url": "../../media/cache/10/10/travel_cover.jpg",
        "source_url": "https://books.toscrape.com/catalogue/synthetic-travel_10/index.html",
    },
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _render_book_html(book: dict[str, Any], *, html_description: str | None = None) -> str:
    template = HTML_TEMPLATE_PATH.read_text(encoding="utf-8")
    desc = html_description if html_description is not None else book["description"]
    replacements = {
        "{{TITLE}}": str(book["title"]),
        "{{CATEGORY}}": str(book["category"]),
        "{{REL_IMAGE_URL}}": str(book["rel_image_url"]),
        "{{PRICE}}": str(book["price"]),
        "{{STOCK}}": str(book["available_stock"]),
        "{{RATING_WORD}}": RATING_WORDS[int(book["rating"])],
        "{{DESCRIPTION}}": desc,
        "{{BOOK_ID}}": str(book["book_id"]),
        "{{REVIEWS}}": str(book["number_of_reviews"]),
    }
    rendered = template
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)
    return rendered


def _get_overall_metrics(metrics: Any) -> Any:
    if hasattr(metrics, "accuracy") and hasattr(metrics, "omitted"):
        return metrics
    for attr in ("overall", "global_metrics", "summary"):
        if hasattr(metrics, attr):
            return getattr(metrics, attr)
    raise AssertionError(f"Cannot locate overall metrics on {type(metrics).__name__}")


def _get_per_field_metrics(metrics: Any) -> dict[str, Any]:
    for attr in ("per_field", "fields", "field_metrics"):
        if hasattr(metrics, attr):
            return getattr(metrics, attr)
    raise AssertionError(f"Cannot locate per-field metrics on {type(metrics).__name__}")


def _metric_val(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _deny(*args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise AssertionError("Real network call attempted during offline M5 test")

    monkeypatch.setattr(requests, "get", _deny)
    monkeypatch.setattr(requests.Session, "request", _deny)
    monkeypatch.setattr(urllib.request, "urlopen", _deny)


def _build_synthetic_workspace(
    tmp_path: Path,
    *,
    include_nbsp_in_first_llm_desc: bool = True,
) -> tuple[ValidationConfig, dict[str, Path]]:
    sample_csv = tmp_path / "data" / "gold_standard" / "sample_50.csv"
    gold_csv = tmp_path / "data" / "gold_standard" / "gold_extraction.csv"
    classical_csv = tmp_path / "data" / "processed" / "books_classical.csv"
    llm_csv = tmp_path / "data" / "processed" / "books_llm.csv"
    llm_evidence_jsonl = tmp_path / "data" / "processed" / "llm_evidence.jsonl"
    raw_dir = tmp_path / "data" / "raw" / "books"
    variants_dir = tmp_path / "data" / "processed" / "m5_robustness_html"
    report_md = tmp_path / "docs" / "reports" / "m5_validation_report.md"
    metrics_json = tmp_path / "docs" / "reports" / "m5_validation_metrics.json"
    chart_png = tmp_path / "docs" / "reports" / "m5_accuracy_latency.png"

    for path in (sample_csv, gold_csv, classical_csv, llm_csv, llm_evidence_jsonl, report_md, metrics_json, chart_png):
        path.parent.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    with sample_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["doc_id", "source_url", "catalogue_url", "assigned_annotator", "assigned_reviewer", "seed"])
        for idx, book in enumerate(SYNTHETIC_BOOKS, start=1):
            writer.writerow([
                book["doc_id"],
                book["source_url"],
                f"https://books.toscrape.com/catalogue/page-{idx}.html",
                "Boris-epn",
                "BrandonFreire",
                "42",
            ])

    gold_cols = ["doc_id", *EVALUATED_FIELDS]
    scraped_cols = ["doc_id", *EVALUATED_FIELDS, "source_url", "scraped_at"]

    with (
        gold_csv.open("w", encoding="utf-8", newline="") as g_fh,
        classical_csv.open("w", encoding="utf-8", newline="") as c_fh,
        llm_csv.open("w", encoding="utf-8", newline="") as l_fh,
        llm_evidence_jsonl.open("w", encoding="utf-8") as ev_fh,
    ):
        g_writer = csv.writer(g_fh)
        c_writer = csv.writer(c_fh)
        l_writer = csv.writer(l_fh)
        g_writer.writerow(gold_cols)
        c_writer.writerow(scraped_cols)
        l_writer.writerow(scraped_cols)

        for idx, book in enumerate(SYNTHETIC_BOOKS):
            abs_img = urljoin(book["source_url"], book["rel_image_url"])
            html_desc = (
                book["description"].replace(" ", "\xa0", 1)
                if include_nbsp_in_first_llm_desc and idx == 0
                else book["description"]
            )
            (raw_dir / f"{book['doc_id']}.html").write_text(
                _render_book_html(book, html_description=html_desc),
                encoding="utf-8",
            )

            g_writer.writerow([
                book["doc_id"],
                book["book_id"],
                book["title"],
                book["category"],
                book["description"],
                book["price"],
                book["currency"],
                str(book["rating"]),
                str(book["available_stock"]),
                str(book["number_of_reviews"]),
                abs_img,
            ])

            c_ts = f"2026-12-30T02:59:{10 + idx:02d}+00:00"
            c_writer.writerow([
                book["doc_id"],
                book["book_id"],
                book["title"],
                book["category"],
                book["description"],
                book["price"],
                book["currency"],
                str(book["rating"]),
                str(book["available_stock"]),
                str(book["number_of_reviews"]),
                abs_img,
                book["source_url"],
                c_ts,
            ])

            l_desc = html_desc if include_nbsp_in_first_llm_desc and idx == 0 else book["description"]
            l_ts = f"2026-12-31T00:45:{idx * 5:02d}+00:00"
            l_writer.writerow([
                book["doc_id"],
                book["book_id"],
                book["title"],
                book["category"],
                l_desc,
                book["llm_price"],
                book["currency"],
                str(book["rating"]),
                str(book["available_stock"]),
                str(book["number_of_reviews"]),
                abs_img,
                book["source_url"],
                l_ts,
            ])

            ev_record = {
                "doc_id": book["doc_id"],
                "estado_extraccion": "ok",
                "evidencias": {
                    "book_id": book["book_id"],
                    "title": book["title"],
                    "category": book["category"],
                    "description": l_desc,
                    "price": book["price"],
                    "currency": "£",
                    "rating": RATING_WORDS[int(book["rating"])],
                    "available_stock": str(book["available_stock"]),
                    "number_of_reviews": str(book["number_of_reviews"]),
                    "image_url": book["rel_image_url"],
                },
            }
            ev_fh.write(json.dumps(ev_record, ensure_ascii=False) + "\n")

    path_map = {
        "sample_50.csv": sample_csv,
        "gold_extraction.csv": gold_csv,
        "books_classical.csv": classical_csv,
        "books_llm.csv": llm_csv,
        "llm_evidence.jsonl": llm_evidence_jsonl,
        "raw/books": raw_dir,
        "m5_robustness_html": variants_dir,
        "m5_validation_report.md": report_md,
        "m5_validation_metrics.json": metrics_json,
        "m5_accuracy_latency.png": chart_png,
    }

    kwargs: dict[str, Any] = {}
    for field in dataclasses.fields(ValidationConfig):
        default_norm = str(field.default).replace("\\", "/")
        for suffix, target in path_map.items():
            if default_norm.endswith(suffix):
                kwargs[field.name] = target
                break

    assert len(kwargs) == len(path_map), (
        f"ValidationConfig fields did not match all 10 expected defaults: matched={sorted(kwargs)}"
    )
    return ValidationConfig(**kwargs), path_map


def _find_values_by_key(obj: Any, target_key: str) -> list[Any]:
    found: list[Any] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == target_key:
                found.append(v)
            found.extend(_find_values_by_key(v, target_key))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_values_by_key(item, target_key))
    return found


def _contains_string_token(obj: Any, token: str) -> bool:
    if isinstance(obj, str):
        return token.lower() in obj.lower()
    if isinstance(obj, dict):
        return any(_contains_string_token(v, token) for v in obj.values())
    if isinstance(obj, list):
        return any(_contains_string_token(v, token) for v in obj)
    return False


# ---------------------------------------------------------------------------
# 1. Public Constants & Small Manually-Calculated Metric Verification
# ---------------------------------------------------------------------------


def test_evaluated_fields_contract() -> None:
    assert EVALUATED_FIELDS == (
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
    )


def test_manual_metric_verification_strict_and_normalized() -> None:
    """Verify every metric on a hand-calculated 3 docs x 10 fields = 30 cells matrix.

    Covers:
    - correct_present, correct_null, omitted, erroneous, invented
    - "0" non-null values vs None
    - whitespace-only string treated as None
    - Decimal price equivalence ("36.5" vs "36.50")
    - description \\xa0 strict fail vs normalized pass
    - missing doc_id row counting 10 omissions + execution_errors += 1 without shrinking denominator (30)
    - unsupported non-null predictions (evidence="" / None) vs legitimate pred is None NOT counted as unsupported
    """
    sample_doc_ids = ["doc_1", "doc_2", "doc_3"]

    gold_rows = {
        "doc_1": {
            "book_id": "00123",
            "title": "Alpha Book",
            "category": "Fiction",
            "description": "Line one two.",
            "price": "36.50",
            "currency": "GBP",
            "rating": "4",
            "available_stock": "0",
            "number_of_reviews": "0",
            "image_url": None,
        },
        "doc_2": {
            "book_id": "00456",
            "title": "Beta Book",
            "category": "",  # empty -> None
            "description": None,
            "price": "19.99",
            "currency": "USD",
            "rating": "5",
            "available_stock": "0",
            "number_of_reviews": "7",
            "image_url": "https://example.com/2.jpg",
        },
        "doc_3": {
            "book_id": "00789",
            "title": "Gamma Book",
            "category": "Science",
            "description": "Gamma desc.",
            "price": "10.00",
            "currency": "EUR",
            "rating": "2",
            "available_stock": "5",
            "number_of_reviews": "1",
            "image_url": "https://example.com/3.jpg",
        },
    }

    # Note: doc_3 is intentionally missing from pred_rows -> 10 omissions + 1 execution_error.
    pred_rows = {
        "doc_1": {
            "book_id": "00123",
            "title": "Alpha Book",
            "category": "Fiction",
            "description": "Line\xa0one  two.",  # strict ERR, normalized CP
            "price": "36.5",  # Decimal equivalence with "36.50"
            "currency": "GBP",
            "rating": "4",
            "available_stock": "0",  # "0" non-null -> CP
            "number_of_reviews": "   \t ",  # whitespace-only -> None -> OMIT
            "image_url": None,  # CN
        },
        "doc_2": {
            "book_id": "456",  # leading-zero lost -> ERR
            "title": "Beta Book",
            "category": "Mystery",  # gold is None -> INV
            "description": "   ",  # whitespace-only -> None -> CN
            "price": "19.99",  # CP, but unsupported (whitespace evidence)
            "currency": None,  # OMIT
            "rating": "3",  # ERR
            "available_stock": None,  # gold "0" vs None -> OMIT
            "number_of_reviews": "7",  # CP, but unsupported (None evidence)
            "image_url": "https://example.com/2.jpg",
        },
    }

    evidence_by_doc = {
        "doc_1": {
            "book_id": "00123",
            "title": "Alpha Book",
            "category": "Fiction",
            "description": "Line one two.",
            "price": "36.50",
            "currency": "£",
            "rating": "Four",
            "available_stock": "0",
            "number_of_reviews": None,  # pred is None -> NOT unsupported
            "image_url": None,  # pred is None -> NOT unsupported
        },
        "doc_2": {
            "book_id": "00456",
            "title": "Beta Book",
            "category": "Mystery",
            "description": None,  # pred is None -> NOT unsupported
            "price": "   ",  # non-null pred with whitespace evidence -> UNSUPPORTED
            "currency": None,  # pred is None -> NOT unsupported
            "rating": "Three",
            "available_stock": None,  # pred is None -> NOT unsupported
            "number_of_reviews": None,  # non-null pred with None evidence -> UNSUPPORTED
            "image_url": "2.jpg",
        },
    }

    status_by_doc = {"doc_1": "ok", "doc_2": "ok"}

    # --- Strict mode assertions ---
    strict_res = evaluate_extraction(
        gold_rows,
        pred_rows,
        sample_doc_ids,
        evidence_by_doc=evidence_by_doc,
        execution_status_by_doc=status_by_doc,
        description_mode="strict",
    )
    sg = _get_overall_metrics(strict_res)
    sf = _get_per_field_metrics(strict_res)

    assert _metric_val(sg, "total_evaluated") == 30
    assert _metric_val(sg, "correct_present") == 11
    assert _metric_val(sg, "correct_null") == 2
    assert _metric_val(sg, "omitted") == 13
    assert _metric_val(sg, "erroneous") == 3
    assert _metric_val(sg, "invented") == 1
    assert _metric_val(sg, "correct") == 13
    assert _metric_val(sg, "gold_present") == 27
    assert _metric_val(sg, "gold_absent") == 3
    assert _metric_val(sg, "accuracy") == pytest.approx(13 / 30)
    assert _metric_val(sg, "accuracy_on_present") == pytest.approx(11 / 27)
    assert _metric_val(sg, "completeness_on_present") == pytest.approx(14 / 27)
    assert _metric_val(sg, "non_null_predictions") == 15
    assert _metric_val(sg, "unsupported_predictions") == 2
    assert _metric_val(sg, "unsupported_rate") == pytest.approx(2 / 15)
    assert _metric_val(sg, "execution_errors") == 1

    expected_strict_per_field = {
        # field: (CP, CN, OMIT, ERR, INV, acc, acc_pres, comp_pres, non_null, unsupp, unsupp_rate)
        "book_id": (1, 0, 1, 1, 0, 1 / 3, 1 / 3, 2 / 3, 2, 0, 0.0),
        "title": (2, 0, 1, 0, 0, 2 / 3, 2 / 3, 2 / 3, 2, 0, 0.0),
        "category": (1, 0, 1, 0, 1, 1 / 3, 0.5, 0.5, 2, 0, 0.0),
        "description": (0, 1, 1, 1, 0, 1 / 3, 0.0, 0.5, 1, 0, 0.0),
        "price": (2, 0, 1, 0, 0, 2 / 3, 2 / 3, 2 / 3, 2, 1, 0.5),
        "currency": (1, 0, 2, 0, 0, 1 / 3, 1 / 3, 1 / 3, 1, 0, 0.0),
        "rating": (1, 0, 1, 1, 0, 1 / 3, 1 / 3, 2 / 3, 2, 0, 0.0),
        "available_stock": (1, 0, 2, 0, 0, 1 / 3, 1 / 3, 1 / 3, 1, 0, 0.0),
        "number_of_reviews": (1, 0, 2, 0, 0, 1 / 3, 1 / 3, 1 / 3, 1, 1, 1.0),
        "image_url": (1, 1, 1, 0, 0, 2 / 3, 0.5, 0.5, 1, 0, 0.0),
    }

    for field, exp in expected_strict_per_field.items():
        fm = sf[field]
        assert _metric_val(fm, "total_evaluated") == 3
        assert _metric_val(fm, "correct_present") == exp[0]
        assert _metric_val(fm, "correct_null") == exp[1]
        assert _metric_val(fm, "omitted") == exp[2]
        assert _metric_val(fm, "erroneous") == exp[3]
        assert _metric_val(fm, "invented") == exp[4]
        assert _metric_val(fm, "accuracy") == pytest.approx(exp[5])
        assert _metric_val(fm, "accuracy_on_present") == pytest.approx(exp[6])
        assert _metric_val(fm, "completeness_on_present") == pytest.approx(exp[7])
        assert _metric_val(fm, "non_null_predictions") == exp[8]
        assert _metric_val(fm, "unsupported_predictions") == exp[9]
        assert _metric_val(fm, "unsupported_rate") == pytest.approx(exp[10])

    # --- Normalized mode assertions ---
    norm_res = evaluate_extraction(
        gold_rows,
        pred_rows,
        sample_doc_ids,
        evidence_by_doc=evidence_by_doc,
        execution_status_by_doc=status_by_doc,
        description_mode="normalized",
    )
    ng = _get_overall_metrics(norm_res)
    nf = _get_per_field_metrics(norm_res)

    assert _metric_val(ng, "total_evaluated") == 30
    assert _metric_val(ng, "correct_present") == 12
    assert _metric_val(ng, "correct_null") == 2
    assert _metric_val(ng, "omitted") == 13
    assert _metric_val(ng, "erroneous") == 2
    assert _metric_val(ng, "invented") == 1
    assert _metric_val(ng, "correct") == 14
    assert _metric_val(ng, "accuracy") == pytest.approx(14 / 30)
    assert _metric_val(ng, "accuracy_on_present") == pytest.approx(12 / 27)
    assert _metric_val(ng, "completeness_on_present") == pytest.approx(14 / 27)
    assert _metric_val(ng, "unsupported_predictions") == 2
    assert _metric_val(ng, "unsupported_rate") == pytest.approx(2 / 15)
    assert _metric_val(ng, "execution_errors") == 1

    desc_norm = nf["description"]
    assert _metric_val(desc_norm, "correct_present") == 1
    assert _metric_val(desc_norm, "correct_null") == 1
    assert _metric_val(desc_norm, "omitted") == 1
    assert _metric_val(desc_norm, "erroneous") == 0
    assert _metric_val(desc_norm, "accuracy") == pytest.approx(2 / 3)
    assert _metric_val(desc_norm, "accuracy_on_present") == pytest.approx(0.5)
    assert _metric_val(desc_norm, "completeness_on_present") == pytest.approx(0.5)


def test_execution_errors_on_non_ok_status_and_all_null_row() -> None:
    gold = {
        "d1": {f: "1" for f in EVALUATED_FIELDS},
        "d2": {f: "1" for f in EVALUATED_FIELDS},
    }
    pred = {
        "d1": {f: "1" for f in EVALUATED_FIELDS},
        "d2": {f: None for f in EVALUATED_FIELDS},  # all-null row
    }
    res = evaluate_extraction(
        gold,
        pred,
        ["d1", "d2"],
        execution_status_by_doc={"d1": "error", "d2": "ok"},
    )
    overall = _get_overall_metrics(res)
    assert _metric_val(overall, "total_evaluated") == 20
    assert _metric_val(overall, "execution_errors") == 2
    assert _metric_val(overall, "correct_present") == 0
    assert _metric_val(overall, "omitted") == 20


def test_failed_status_row_with_residual_values_scores_as_omitted_not_correct() -> None:
    gold = {
        "d1": {
            "book_id": "00123",
            "title": "Alpha",
            "category": "Fiction",
            "description": "Desc",
            "price": "12.50",
            "currency": "GBP",
            "rating": "4",
            "available_stock": "3",
            "number_of_reviews": "0",
            "image_url": None,  # absent in gold
        }
    }
    pred = {
        "d1": {
            "book_id": "00123",
            "title": "Alpha",
            "category": "Fiction",
            "description": "Desc",
            "price": "12.50",
            "currency": "GBP",
            "rating": "4",
            "available_stock": "3",
            "number_of_reviews": "0",
            "image_url": "https://example.com/residual.jpg",  # residual non-null on failed row
        }
    }
    ev = {"d1": {f: None for f in EVALUATED_FIELDS}}
    res = evaluate_extraction(
        gold,
        pred,
        ["d1"],
        evidence_by_doc=ev,
        execution_status_by_doc={"d1": "error"},
    )
    overall = _get_overall_metrics(res)
    assert _metric_val(overall, "execution_errors") == 1
    assert _metric_val(overall, "correct_present") == 0
    assert _metric_val(overall, "omitted") == 9
    assert _metric_val(overall, "correct_null") == 1
    assert _metric_val(overall, "invented") == 0
    assert _metric_val(overall, "unsupported_predictions") == 0


def test_gold_validation_rejects_missing_docs_duplicates_and_missing_columns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    # 1. Missing doc in BOTH gold and pred must NOT score as 10 correct_nulls (100%)
    with pytest.raises(ValueError, match="Missing gold standard rows"):
        evaluate_extraction(
            {"d1": {f: "x" for f in EVALUATED_FIELDS}},
            {"d1": {f: "x" for f in EVALUATED_FIELDS}},
            ["d1", "d_missing"],
        )

    # 2. Duplicate doc_id in sample_doc_ids
    with pytest.raises(ValueError, match="Duplicate doc_id"):
        evaluate_extraction(
            {"d1": {f: "x" for f in EVALUATED_FIELDS}},
            {"d1": {f: "x" for f in EVALUATED_FIELDS}},
            ["d1", "d1"],
        )

    # 3. Duplicate doc_id row in gold_rows sequence
    gold_seq = [
        {"doc_id": "d1", **{f: "x" for f in EVALUATED_FIELDS}},
        {"doc_id": "d1", **{f: "y" for f in EVALUATED_FIELDS}},
    ]
    with pytest.raises(ValueError, match="Duplicate doc_id"):
        evaluate_extraction(gold_seq, {}, ["d1"])

    # 4. Missing required column in gold_csv inside run_validation
    config, paths = _build_synthetic_workspace(tmp_path)
    gold_path = paths["gold_extraction.csv"]
    gold_path.write_text("doc_id,title\nd01_art,Only Title\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required column"):
        run_validation(config)

    # 5. Missing sample doc_id row in gold_csv inside run_validation
    config2, paths2 = _build_synthetic_workspace(tmp_path / "case2")
    rows = paths2["gold_extraction.csv"].read_text(encoding="utf-8").splitlines()
    paths2["gold_extraction.csv"].write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing gold standard rows"):
        run_validation(config2)

    # 6. Duplicate doc_id row in gold_csv inside run_validation
    config3, paths3 = _build_synthetic_workspace(tmp_path / "case3")
    rows3 = paths3["gold_extraction.csv"].read_text(encoding="utf-8").splitlines()
    paths3["gold_extraction.csv"].write_text("\n".join(rows3 + [rows3[1]]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate doc_id"):
        run_validation(config3)


# ---------------------------------------------------------------------------
# 2. Comparison Edge Cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "gold_val", "pred_val", "mode", "expected"),
    [
        # Decimal price equivalence & invalid/non-finite handling
        ("price", "36.50", "36.5", "strict", True),
        ("price", "0.00", "0", "strict", True),
        ("price", "10.00", "NaN", "strict", False),
        ("price", "NaN", "NaN", "strict", False),
        ("price", "Infinity", "Infinity", "strict", False),
        ("price", "10.00", "abc", "strict", False),
        ("price", "10.00", "£10.00", "strict", False),
        # Leading-zero book_id preserved
        ("book_id", "001", "1", "strict", False),
        ("book_id", "001", " 001 ", "strict", True),
        # Strict integer fields reject booleans and floats
        ("rating", "4", 4, "strict", True),
        ("rating", "4", "4.5", "strict", False),
        ("rating", "4", "4.0", "strict", False),
        ("rating", "1", True, "strict", False),
        ("available_stock", "0", False, "strict", False),
        ("number_of_reviews", "0", 0, "strict", True),
        ("number_of_reviews", "1", "True", "strict", False),
        # Description strict vs normalized
        ("description", "Hello world", "Hello\xa0world", "strict", False),
        ("description", "Hello world", "Hello\xa0world", "normalized", True),
        ("description", "A B", "A \n\t B", "strict", False),
        ("description", "A B", "A \n\t B", "normalized", True),
        # Null / whitespace / "0" boundaries
        ("title", None, "   \t\n ", "strict", True),
        ("title", "", None, "strict", True),
        ("available_stock", "0", None, "strict", False),
        ("available_stock", "0", "   ", "strict", False),
    ],
)
def test_compare_field_values_edge_cases(
    field: str,
    gold_val: Any,
    pred_val: Any,
    mode: str,
    expected: bool,
) -> None:
    assert compare_field_values(field, gold_val, pred_val, description_mode=mode) is expected


# ---------------------------------------------------------------------------
# 3. Robustness Selection, Perturbations, Gold Validity & M3 Delta
# ---------------------------------------------------------------------------


def test_select_robustness_sample_distinct_categories_and_fallback() -> None:
    # 12 docs across 10 distinct categories (unsorted input order)
    entries_12 = [
        {"doc_id": f"z_{i:02d}", "source_url": f"https://books.toscrape.com/{i}"}
        for i in range(12, 0, -1)
    ]
    categories_12 = [
        "Travel", "Science", "Poetry", "Mystery", "History",
        "Fiction", "Fantasy", "Classics", "Biography", "Art",
        "Travel", "Art",
    ]
    gold_12 = {
        entry["doc_id"]: {"category": cat}
        for entry, cat in zip(entries_12, categories_12)
    }
    selected = select_robustness_sample(entries_12, gold_12, n=10)
    assert len(selected) == 10
    assert len(set(selected)) == 10
    assert len({gold_12[d]["category"] for d in selected}) == 10

    # < 10 distinct categories fallback: 12 docs spanning only 3 categories
    entries_few_cats = [
        {"doc_id": f"doc_{i:02d}", "source_url": f"https://books.toscrape.com/{i}"}
        for i in range(12, 0, -1)
    ]
    cats_3 = ["Zebra", "Alpha", "Middle"] * 4
    gold_few_cats = {
        entry["doc_id"]: {"category": cat}
        for entry, cat in zip(entries_few_cats, cats_3)
    }
    selected_fb = select_robustness_sample(entries_few_cats, gold_few_cats, n=10)
    assert len(selected_fb) == 10
    assert len(set(selected_fb)) == 10
    # Must cover all 3 available categories first
    assert {gold_few_cats[d]["category"] for d in selected_fb} == {"Alpha", "Middle", "Zebra"}


def test_robustness_variants_gold_validity_and_m3_delta(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    variants_dir = tmp_path / "variants"
    raw_dir.mkdir()

    sample_entries = [
        {"doc_id": b["doc_id"], "source_url": b["source_url"]}
        for b in SYNTHETIC_BOOKS
    ]
    gold_by_doc: dict[str, dict[str, str]] = {}
    original_hashes: dict[str, str] = {}

    for book in SYNTHETIC_BOOKS:
        html_text = _render_book_html(book)
        html_path = raw_dir / f"{book['doc_id']}.html"
        html_path.write_text(html_text, encoding="utf-8")
        original_hashes[book["doc_id"]] = hashlib.sha256(html_path.read_bytes()).hexdigest()
        gold_by_doc[book["doc_id"]] = {
            "doc_id": book["doc_id"],
            "book_id": str(book["book_id"]),
            "title": str(book["title"]),
            "category": str(book["category"]),
            "description": str(book["description"]),
            "price": str(book["price"]),
            "currency": str(book["currency"]),
            "rating": str(book["rating"]),
            "available_stock": str(book["available_stock"]),
            "number_of_reviews": str(book["number_of_reviews"]),
            "image_url": urljoin(book["source_url"], book["rel_image_url"]),
        }

    variants_meta = build_robustness_variants(sample_entries, raw_dir, gold_by_doc, variants_dir)
    assert len(variants_meta) == 10

    # Originals must remain completely untouched
    for doc_id, expected_hash in original_hashes.items():
        assert hashlib.sha256((raw_dir / f"{doc_id}.html").read_bytes()).hexdigest() == expected_hash

    # Verify gold validity in all 10 modified HTML files
    for book in SYNTHETIC_BOOKS:
        variant_path = variants_dir / f"{book['doc_id']}.html"
        assert variant_path.is_file(), f"Missing variant HTML for {book['doc_id']}"
        variant_html = variant_path.read_text(encoding="utf-8")
        missing = verify_gold_validity_in_html(variant_html, gold_by_doc[book["doc_id"]])
        assert missing == [], f"Gold validity check failed for {book['doc_id']}: missing={missing}"

    # Negative check for verify_gold_validity_in_html
    corrupted_html = (raw_dir / f"{SYNTHETIC_BOOKS[0]['doc_id']}.html").read_text(encoding="utf-8").replace(
        SYNTHETIC_BOOKS[0]["book_id"], "9999999999999999"
    )
    assert verify_gold_validity_in_html(corrupted_html, gold_by_doc[SYNTHETIC_BOOKS[0]["doc_id"]]) != []

    # Run frozen M3 extractor on originals vs variants
    doc_ids = [b["doc_id"] for b in SYNTHETIC_BOOKS]
    orig_preds, orig_latencies, orig_errors = measure_classical_runtime(sample_entries, raw_dir)
    mod_preds, mod_latencies, mod_errors = measure_classical_runtime(sample_entries, variants_dir)

    assert len(orig_latencies) == 10
    assert len(mod_latencies) == 10
    assert orig_errors == []

    orig_metrics = evaluate_extraction(gold_by_doc, orig_preds, doc_ids)
    mod_metrics = evaluate_extraction(gold_by_doc, mod_preds, doc_ids)
    orig_acc = _metric_val(_get_overall_metrics(orig_metrics), "accuracy")
    mod_acc = _metric_val(_get_overall_metrics(mod_metrics), "accuracy")

    assert orig_acc == pytest.approx(1.0)
    assert mod_acc < orig_acc
    delta_accuracy = mod_acc - orig_acc
    assert delta_accuracy < 0.0

    # At least 2 benign variants should remain 100% resilient (10/10 fields correct)
    resilient_docs = [
        doc_id
        for doc_id in doc_ids
        if all(
            compare_field_values(field, gold_by_doc[doc_id][field], mod_preds[doc_id][field])
            for field in EVALUATED_FIELDS
        )
    ]
    assert len(resilient_docs) >= 2, f"Expected >=2 benign-resilient variants, got {resilient_docs}"
    assert len(resilient_docs) < 10, "Expected structural perturbations to degrade M3 on most variants"


# ---------------------------------------------------------------------------
# 4. M4 Robustness (Mocked Fallback + Mocked OpenAI urljoin Post-Processing)
# ---------------------------------------------------------------------------


def test_m4_robustness_graceful_fallback_when_api_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    for key in ("LLM_API_KEY", "OPENROUTER_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)

    config, paths = _build_synthetic_workspace(tmp_path)
    result = run_validation(config)

    assert isinstance(result, dict)
    assert paths["m5_validation_metrics.json"].is_file()
    assert paths["m5_validation_report.md"].is_file()
    assert paths["m5_accuracy_latency.png"].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    payload = json.loads(paths["m5_validation_metrics.json"].read_text(encoding="utf-8"))
    assert _contains_string_token(payload, "unavailable")


def test_m4_robustness_graceful_fallback_when_openai_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "offline-mock-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.mock.local/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-model")

    def _failing_openai(**kwargs: Any) -> Any:
        raise RuntimeError("Simulated offline API connection failure")

    monkeypatch.setattr("openai.OpenAI", _failing_openai)
    if hasattr(validation_mod, "OpenAI"):
        monkeypatch.setattr(validation_mod, "OpenAI", _failing_openai)

    config, paths = _build_synthetic_workspace(tmp_path)
    result = run_validation(config)
    assert isinstance(result, dict)
    assert paths["m5_validation_metrics.json"].is_file()
    assert paths["m5_validation_report.md"].is_file()


def test_m4_robustness_mocked_openai_and_urljoin_postprocessing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "offline-mock-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.mock.local/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-model")

    books_by_upc = {b["book_id"]: b for b in SYNTHETIC_BOOKS}
    observed_relative_images: list[str] = []

    def _mock_create(**kwargs: Any) -> Any:
        prompt_text = "\n".join(str(m.get("content", "")) for m in kwargs.get("messages", []))
        matched_book = next(
            (book for upc, book in books_by_upc.items() if upc in prompt_text),
            SYNTHETIC_BOOKS[0],
        )
        # Return relative image_url so src/validation.py must apply urljoin(source_url, campos["image_url"])
        rel_img = matched_book["rel_image_url"]
        observed_relative_images.append(rel_img)
        response_payload = {
            "campos": {
                "book_id": matched_book["book_id"],
                "title": matched_book["title"],
                "category": matched_book["category"],
                "description": matched_book["description"],
                "price": float(matched_book["price"]),
                "currency": matched_book["currency"],
                "rating": int(matched_book["rating"]),
                "available_stock": int(matched_book["available_stock"]),
                "number_of_reviews": int(matched_book["number_of_reviews"]),
                "image_url": rel_img,
            },
            "evidencias": {
                "book_id": matched_book["book_id"],
                "title": matched_book["title"],
                "category": matched_book["category"],
                "description": matched_book["description"],
                "price": matched_book["price"],
                "currency": "£",
                "rating": RATING_WORDS[int(matched_book["rating"])],
                "available_stock": str(matched_book["available_stock"]),
                "number_of_reviews": str(matched_book["number_of_reviews"]),
                "image_url": rel_img,
            },
        }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response_payload)))]
        )

    mock_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_mock_create)))
    monkeypatch.setattr("openai.OpenAI", lambda **kwargs: mock_client)
    if hasattr(validation_mod, "OpenAI"):
        monkeypatch.setattr(validation_mod, "OpenAI", lambda **kwargs: mock_client)

    config, paths = _build_synthetic_workspace(tmp_path, include_nbsp_in_first_llm_desc=False)
    result = run_validation(config)

    assert observed_relative_images, "Mocked OpenAI client should have been invoked for M4 robustness"
    assert all(not img.startswith("http") for img in observed_relative_images)

    payload = json.loads(paths["m5_validation_metrics.json"].read_text(encoding="utf-8"))
    assert isinstance(result, dict)
    # Confirm M4 robustness ran and did not fall back to unavailable
    robustness_section = payload.get("robustness", payload)
    assert not _contains_string_token(robustness_section, "unavailable")

    m4_subdicts = [
        v
        for k, v in (robustness_section.items() if isinstance(robustness_section, dict) else [])
        if any(tok in k.lower() for tok in ("m4", "llm"))
    ]
    target_for_acc = m4_subdicts if m4_subdicts else [robustness_section]
    accuracies = _find_values_by_key(target_for_acc, "accuracy")
    assert any(isinstance(v, (int, float)) and v == pytest.approx(1.0) for v in accuracies)


def test_m4_robustness_logs_per_attempt_and_flags_partial_api_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "offline-mock-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.mock.local/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-model")

    config, paths = _build_synthetic_workspace(tmp_path, include_nbsp_in_first_llm_desc=False)
    books_by_upc = {b["book_id"]: b for b in SYNTHETIC_BOOKS}
    doc_retry_ok = SYNTHETIC_BOOKS[1]["doc_id"]  # T02 (accepted by validator)
    doc_val_fail = SYNTHETIC_BOOKS[8]["doc_id"]  # T09 (benign, forced invalid JSON)
    doc_api_fail = SYNTHETIC_BOOKS[5]["doc_id"]  # T06 (benign, forced API error)
    attempts_seen: dict[str, int] = {}

    def _valid_payload(book: dict[str, Any]) -> str:
        return json.dumps({
            "campos": {
                "book_id": book["book_id"],
                "title": book["title"],
                "category": book["category"],
                "description": book["description"],
                "price": float(book["price"]),
                "currency": book["currency"],
                "rating": int(book["rating"]),
                "available_stock": int(book["available_stock"]),
                "number_of_reviews": int(book["number_of_reviews"]),
                "image_url": book["rel_image_url"],
            },
            "evidencias": {
                "book_id": book["book_id"],
                "title": book["title"],
                "category": book["category"],
                "description": book["description"],
                "price": book["price"],
                "currency": "£",
                "rating": RATING_WORDS[int(book["rating"])],
                "available_stock": str(book["available_stock"]),
                "number_of_reviews": str(book["number_of_reviews"]),
                "image_url": book["rel_image_url"],
            },
        })

    def _mock_create(**kwargs: Any) -> Any:
        prompt_text = "\n".join(str(m.get("content", "")) for m in kwargs.get("messages", []))
        matched_book = next(
            (book for upc, book in books_by_upc.items() if upc in prompt_text),
            SYNTHETIC_BOOKS[0],
        )
        doc_id = matched_book["doc_id"]
        attempts_seen[doc_id] = attempts_seen.get(doc_id, 0) + 1
        if doc_id == doc_api_fail:
            raise RuntimeError("HTTP 503 overloaded")
        if doc_id == doc_val_fail:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))]
            )
        if doc_id == doc_retry_ok and attempts_seen[doc_id] == 1:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))]
            )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=_valid_payload(matched_book)))]
        )

    mock_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_mock_create)))
    monkeypatch.setattr("openai.OpenAI", lambda **kwargs: mock_client)
    if hasattr(validation_mod, "OpenAI"):
        monkeypatch.setattr(validation_mod, "OpenAI", lambda **kwargs: mock_client)

    run_validation(config)
    payload = json.loads(paths["m5_validation_metrics.json"].read_text(encoding="utf-8"))
    m4_rob = payload["robustness"]["m4"]

    assert m4_rob["status"] == "partial_error"
    assert m4_rob["api_error_docs"] == [doc_api_fail]
    assert doc_val_fail in m4_rob["validator_rejected_docs"]
    assert doc_retry_ok not in m4_rob["validator_rejected_docs"]
    assert doc_api_fail not in m4_rob["validator_rejected_docs"]
    assert len(m4_rob["validator_rejected_docs"]) == 8  # T09 + the 7 selector-perturbed variants
    assert "partial" in (m4_rob["reason"] or "").lower() or "parcial" in (m4_rob["reason"] or "").lower()
    assert m4_rob["impact"]

    logs_by_doc: dict[str, list[dict[str, Any]]] = {}
    for entry in m4_rob["attempt_logs"]:
        logs_by_doc.setdefault(entry["doc_id"], []).append(entry)

    assert [e["error_type"] for e in logs_by_doc[doc_retry_ok]] == ["validator_rejection", "ok"]
    assert [e["error_type"] for e in logs_by_doc[doc_api_fail]] == ["api_error"]
    assert all(e["error_type"] == "validator_rejection" for e in logs_by_doc[doc_val_fail])

    report_text = paths["m5_validation_report.md"].read_text(encoding="utf-8")
    assert "partial_error" in report_text
    assert "api_error" in report_text
    assert "validator_rejection" in report_text


def test_m4_robustness_validator_only_failures_keep_ok_with_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "offline-mock-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.mock.local/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-model")

    config, paths = _build_synthetic_workspace(tmp_path, include_nbsp_in_first_llm_desc=False)
    books_by_upc = {b["book_id"]: b for b in SYNTHETIC_BOOKS}
    doc_val_fail = SYNTHETIC_BOOKS[0]["doc_id"]

    def _mock_create(**kwargs: Any) -> Any:
        prompt_text = "\n".join(str(m.get("content", "")) for m in kwargs.get("messages", []))
        matched_book = next(
            (book for upc, book in books_by_upc.items() if upc in prompt_text),
            SYNTHETIC_BOOKS[0],
        )
        if matched_book["doc_id"] == doc_val_fail:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="invalid json"))]
            )
        payload = {
            "campos": {
                "book_id": matched_book["book_id"],
                "title": matched_book["title"],
                "category": matched_book["category"],
                "description": matched_book["description"],
                "price": float(matched_book["price"]),
                "currency": matched_book["currency"],
                "rating": int(matched_book["rating"]),
                "available_stock": int(matched_book["available_stock"]),
                "number_of_reviews": int(matched_book["number_of_reviews"]),
                "image_url": matched_book["rel_image_url"],
            },
            "evidencias": {
                "book_id": matched_book["book_id"],
                "title": matched_book["title"],
                "category": matched_book["category"],
                "description": matched_book["description"],
                "price": matched_book["price"],
                "currency": "£",
                "rating": RATING_WORDS[int(matched_book["rating"])],
                "available_stock": str(matched_book["available_stock"]),
                "number_of_reviews": str(matched_book["number_of_reviews"]),
                "image_url": matched_book["rel_image_url"],
            },
        }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )

    mock_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_mock_create)))
    monkeypatch.setattr("openai.OpenAI", lambda **kwargs: mock_client)
    if hasattr(validation_mod, "OpenAI"):
        monkeypatch.setattr(validation_mod, "OpenAI", lambda **kwargs: mock_client)

    run_validation(config)
    payload = json.loads(paths["m5_validation_metrics.json"].read_text(encoding="utf-8"))
    m4_rob = payload["robustness"]["m4"]

    assert m4_rob["status"] == "ok"
    assert m4_rob["api_error_docs"] == []
    assert doc_val_fail in m4_rob["validator_rejected_docs"]
    assert len(m4_rob["validator_rejected_docs"]) == 7  # T01, T03, T04, T05, T07, T08, T10
    assert "0 errores de API" in (m4_rob["reason"] or "")


# ---------------------------------------------------------------------------
# 5. End-to-End Offline CLI Verification in tmp_path
# ---------------------------------------------------------------------------


def test_cli_end_to_end_offline_in_tmp_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    for key in ("LLM_API_KEY", "OPENROUTER_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)

    _, paths = _build_synthetic_workspace(tmp_path, include_nbsp_in_first_llm_desc=True)

    config_defaults_by_field = {
        f.name: str(f.default).replace("\\", "/")
        for f in dataclasses.fields(ValidationConfig)
        if f.default is not dataclasses.MISSING
    }
    parser = build_arg_parser()
    argv: list[str] = []
    for action in parser._actions:
        if not action.option_strings:
            continue
        candidate_norm = (
            str(action.default).replace("\\", "/")
            if action.default is not None
            else config_defaults_by_field.get(action.dest, "")
        )
        for suffix, target in paths.items():
            if candidate_norm.endswith(suffix):
                argv.extend([action.option_strings[-1], str(target)])
                break

    assert argv, "build_arg_parser() should expose configurable path options matching ValidationConfig defaults"

    exit_code = main(argv)
    assert exit_code == 0

    metrics_file = paths["m5_validation_metrics.json"]
    report_file = paths["m5_validation_report.md"]
    chart_file = paths["m5_accuracy_latency.png"]

    assert metrics_file.is_file() and metrics_file.stat().st_size > 0
    assert report_file.is_file() and report_file.stat().st_size > 0
    assert chart_file.is_file() and chart_file.stat().st_size > 0

    metrics_data = json.loads(metrics_file.read_text(encoding="utf-8"))
    assert isinstance(metrics_data, dict)

    report_text = report_file.read_text(encoding="utf-8")
    assert "M3" in report_text and "M4" in report_text

    chart_bytes = chart_file.read_bytes()
    assert chart_bytes.startswith(b"\x89PNG\r\n\x1a\n")
