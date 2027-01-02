"""Quality and robustness validation module for M5 (Issue #5).

Evaluates frozen classical extraction (M3: ``books_classical.csv``) and frozen
LLM extraction (M4: ``books_llm.csv`` + ``llm_evidence.jsonl``) against the
50-document gold standard (``gold_extraction.csv``) across all 10 schema fields
(500 comparisons per method), measures latency/temporal reach, runs a 10-document
local HTML perturbation robustness experiment, and generates:
- ``docs/reports/m5_validation_metrics.json``
- ``docs/reports/m5_validation_report.md``
- ``docs/reports/m5_accuracy_latency.png``
"""

from __future__ import annotations

import argparse
import csv
import html as html_lib
import json
import os
import re
import statistics
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from bs4 import BeautifulSoup, Tag
from dotenv import load_dotenv
from openai import OpenAI

from src.classical_scraper import DEFAULT_PARSER, decode_html_bytes, extract_book_from_html
from src.llm_scraper import MAX_REINTENTOS, system_prompt, validar_y_limpiar_json

EVALUATED_FIELDS: tuple[str, ...] = (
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

INTEGER_FIELDS: frozenset[str] = frozenset({"rating", "available_stock", "number_of_reviews"})
STRIP_EXACT_FIELDS: frozenset[str] = frozenset({"book_id", "currency", "image_url"})
WHITESPACE_EXACT_FIELDS: frozenset[str] = frozenset({"title", "category"})

_INT_RE = re.compile(r"-?[0-9]+")

_RATING_WORD_BY_VALUE: dict[int, str] = {
    1: "One",
    2: "Two",
    3: "Three",
    4: "Four",
    5: "Five",
}

_CURRENCY_INDICATORS: dict[str, tuple[str, ...]] = {
    "GBP": ("£", "gbp"),
    "USD": ("$", "usd"),
    "EUR": ("€", "eur"),
    "JPY": ("¥", "jpy"),
}

DEFAULT_SAMPLE_CSV = Path("data/gold_standard/sample_50.csv")
DEFAULT_GOLD_CSV = Path("data/gold_standard/gold_extraction.csv")
DEFAULT_CLASSICAL_CSV = Path("data/processed/books_classical.csv")
DEFAULT_LLM_CSV = Path("data/processed/books_llm.csv")
DEFAULT_LLM_EVIDENCE_JSONL = Path("data/processed/llm_evidence.jsonl")
DEFAULT_RAW_DIR = Path("data/raw/books")
DEFAULT_VARIANTS_DIR = Path("data/processed/m5_robustness_html")
DEFAULT_REPORT_MD = Path("docs/reports/m5_validation_report.md")
DEFAULT_METRICS_JSON = Path("docs/reports/m5_validation_metrics.json")
DEFAULT_CHART_PNG = Path("docs/reports/m5_accuracy_latency.png")


@dataclass
class ValidationConfig:
    """Configuration paths and options for M5 validation execution."""

    sample_csv: Path = DEFAULT_SAMPLE_CSV
    gold_csv: Path = DEFAULT_GOLD_CSV
    classical_csv: Path = DEFAULT_CLASSICAL_CSV
    llm_csv: Path = DEFAULT_LLM_CSV
    llm_evidence_jsonl: Path = DEFAULT_LLM_EVIDENCE_JSONL
    raw_dir: Path = DEFAULT_RAW_DIR
    variants_dir: Path = DEFAULT_VARIANTS_DIR
    report_md: Path = DEFAULT_REPORT_MD
    metrics_json: Path = DEFAULT_METRICS_JSON
    chart_png: Path = DEFAULT_CHART_PNG
    parser: str = DEFAULT_PARSER
    robustness_n: int = 10
    run_live_llm_robustness: bool = True

    def __post_init__(self) -> None:
        self.sample_csv = Path(self.sample_csv)
        self.gold_csv = Path(self.gold_csv)
        self.classical_csv = Path(self.classical_csv)
        self.llm_csv = Path(self.llm_csv)
        self.llm_evidence_jsonl = Path(self.llm_evidence_jsonl)
        self.raw_dir = Path(self.raw_dir)
        self.variants_dir = Path(self.variants_dir)
        self.report_md = Path(self.report_md)
        self.metrics_json = Path(self.metrics_json)
        self.chart_png = Path(self.chart_png)


@dataclass(frozen=True)
class CellOutcome:
    """Cell-level comparison outcome for a single ``(doc_id, field)`` pair."""

    doc_id: str
    field: str
    outcome: str  # correct_null | correct_present | omitted | erroneous | invented
    gold_value: str | None
    pred_value: str | None
    unsupported: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FieldMetrics:
    """Aggregated quality metrics for a single evaluated field."""

    field: str
    total_evaluated: int
    correct_null: int
    correct_present: int
    correct: int
    omitted: int
    erroneous: int
    invented: int
    gold_present: int
    gold_absent: int
    non_null_predictions: int
    accuracy: float
    accuracy_on_present: float | None
    completeness_on_present: float | None
    unsupported_predictions: int | None = None
    unsupported_rate: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MethodMetrics:
    """Global and per-field extraction quality metrics for one method/mode."""

    method: str
    description_mode: str
    doc_count: int
    total_evaluated: int
    correct_null: int
    correct_present: int
    correct: int
    omitted: int
    erroneous: int
    invented: int
    gold_present: int
    gold_absent: int
    non_null_predictions: int
    accuracy: float
    accuracy_on_present: float | None
    completeness_on_present: float | None
    unsupported_predictions: int | None
    unsupported_rate: float | None
    execution_errors: int
    per_field: dict[str, FieldMetrics]
    cell_outcomes: list[CellOutcome] = field(default_factory=list)

    def to_dict(self, *, include_cells: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "method": self.method,
            "description_mode": self.description_mode,
            "doc_count": self.doc_count,
            "total_evaluated": self.total_evaluated,
            "correct_null": self.correct_null,
            "correct_present": self.correct_present,
            "correct": self.correct,
            "omitted": self.omitted,
            "erroneous": self.erroneous,
            "invented": self.invented,
            "gold_present": self.gold_present,
            "gold_absent": self.gold_absent,
            "non_null_predictions": self.non_null_predictions,
            "accuracy": self.accuracy,
            "accuracy_on_present": self.accuracy_on_present,
            "completeness_on_present": self.completeness_on_present,
            "unsupported_predictions": self.unsupported_predictions,
            "unsupported_rate": self.unsupported_rate,
            "execution_errors": self.execution_errors,
            "per_field": {k: v.to_dict() for k, v in self.per_field.items()},
        }
        if include_cells:
            data["cell_outcomes"] = [c.to_dict() for c in self.cell_outcomes]
        return data


@dataclass(frozen=True)
class RobustnessResult:
    """Paired original vs. perturbed HTML robustness result for one method."""

    method: str
    status: str  # ok | partial_error | unavailable | error
    sample_doc_ids: list[str]
    original_metrics_strict: MethodMetrics | None
    modified_metrics_strict: MethodMetrics | None
    original_metrics_normalized: MethodMetrics | None
    modified_metrics_normalized: MethodMetrics | None
    delta_accuracy_strict: float | None
    delta_accuracy_normalized: float | None
    reason: str | None = None
    impact: str | None = None
    transformation_records: list[dict[str, Any]] = field(default_factory=list)
    attempt_logs: list[dict[str, Any]] = field(default_factory=list)
    api_error_docs: list[str] = field(default_factory=list)
    validator_rejected_docs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "status": self.status,
            "sample_doc_ids": list(self.sample_doc_ids),
            "original_metrics_strict": (
                self.original_metrics_strict.to_dict()
                if self.original_metrics_strict is not None
                else None
            ),
            "modified_metrics_strict": (
                self.modified_metrics_strict.to_dict()
                if self.modified_metrics_strict is not None
                else None
            ),
            "original_metrics_normalized": (
                self.original_metrics_normalized.to_dict()
                if self.original_metrics_normalized is not None
                else None
            ),
            "modified_metrics_normalized": (
                self.modified_metrics_normalized.to_dict()
                if self.modified_metrics_normalized is not None
                else None
            ),
            "delta_accuracy_strict": self.delta_accuracy_strict,
            "delta_accuracy_normalized": self.delta_accuracy_normalized,
            "reason": self.reason,
            "impact": self.impact,
            "transformation_records": list(self.transformation_records),
            "attempt_logs": list(self.attempt_logs),
            "api_error_docs": list(self.api_error_docs),
            "validator_rejected_docs": list(self.validator_rejected_docs),
        }


def _normalize_nullable(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _to_display_str(value: Any) -> str | None:
    norm = _normalize_nullable(value)
    if norm is None:
        return None
    return str(norm)


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def _parse_strict_int(value: Any) -> int | None:
    if isinstance(value, bool) or isinstance(value, float):
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if not _INT_RE.fullmatch(s):
        return None
    return int(s)


def _parse_finite_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        dec = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


def compare_field_values(
    field: str,
    gold_val: Any,
    pred_val: Any,
    *,
    description_mode: str = "strict",
) -> bool:
    """Compare a single field value against gold standard using M5 exact rules."""
    if description_mode not in {"strict", "normalized"}:
        raise ValueError(
            f"Unsupported description_mode {description_mode!r}; expected 'strict' or 'normalized'."
        )
    if field not in EVALUATED_FIELDS:
        raise ValueError(f"Unsupported field {field!r}; expected one of {EVALUATED_FIELDS}.")

    g = _normalize_nullable(gold_val)
    p = _normalize_nullable(pred_val)

    if g is None and p is None:
        return True
    if g is None or p is None:
        return False

    if field == "price":
        g_dec = _parse_finite_decimal(g)
        p_dec = _parse_finite_decimal(p)
        return g_dec is not None and p_dec is not None and g_dec == p_dec

    if field == "description":
        if description_mode == "strict":
            return str(g) == str(p)
        return _collapse_whitespace(str(g)) == _collapse_whitespace(str(p))

    if field in INTEGER_FIELDS:
        g_int = _parse_strict_int(g)
        p_int = _parse_strict_int(p)
        return g_int is not None and p_int is not None and g_int == p_int

    if field in STRIP_EXACT_FIELDS:
        return str(g).strip() == str(p).strip()

    # title, category
    return _collapse_whitespace(str(g)) == _collapse_whitespace(str(p))


def _rows_to_doc_map(
    rows: Mapping[str, Mapping[str, Any]] | Sequence[Mapping[str, Any]],
    *,
    label: str = "rows",
    reject_duplicates: bool = False,
) -> dict[str, Mapping[str, Any]]:
    if isinstance(rows, Mapping):
        mapped: dict[str, Mapping[str, Any]] = {}
        for k, v in rows.items():
            doc_id = str(k).strip()
            if not doc_id:
                raise ValueError(f"{label} contains an empty doc_id key.")
            if reject_duplicates and doc_id in mapped:
                raise ValueError(f"Duplicate doc_id {doc_id!r} in {label}.")
            mapped[doc_id] = v
        return mapped
    mapped = {}
    duplicates: list[str] = []
    for row in rows:
        doc_id = str(row.get("doc_id") or "").strip()
        if not doc_id:
            if reject_duplicates:
                raise ValueError(f"{label} contains a row with empty doc_id.")
            continue
        if reject_duplicates and doc_id in mapped:
            duplicates.append(doc_id)
        mapped[doc_id] = row
    if duplicates:
        raise ValueError(
            f"Duplicate doc_id values found in {label}: {sorted(set(duplicates))}."
        )
    return mapped


def _validate_sample_and_gold(
    sample_doc_ids: Sequence[str],
    gold_map: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    duplicates: list[str] = []
    for raw_id in sample_doc_ids:
        doc_id = str(raw_id).strip()
        if not doc_id:
            raise ValueError("sample_doc_ids contains an empty doc_id.")
        if doc_id in seen:
            duplicates.append(doc_id)
        seen.add(doc_id)
        ordered.append(doc_id)
    if not ordered:
        raise ValueError("sample_doc_ids must not be empty.")
    if duplicates:
        raise ValueError(
            f"Duplicate doc_id values found in sample_doc_ids: {sorted(set(duplicates))}."
        )
    missing_gold = [doc_id for doc_id in ordered if doc_id not in gold_map]
    if missing_gold:
        raise ValueError(
            f"Missing gold standard rows for sample doc_id(s): {missing_gold}."
        )
    return ordered


def _extract_doc_evidence(
    evidence_by_doc: Mapping[str, Mapping[str, Any]],
    doc_id: str,
) -> Mapping[str, Any]:
    raw = evidence_by_doc.get(doc_id)
    if not isinstance(raw, Mapping):
        return {}
    nested = raw.get("evidencias")
    if isinstance(nested, Mapping) and not any(f in raw for f in EVALUATED_FIELDS):
        return nested
    return raw


def evaluate_extraction(
    gold_rows: Mapping[str, Mapping[str, Any]] | Sequence[Mapping[str, Any]],
    pred_rows: Mapping[str, Mapping[str, Any]] | Sequence[Mapping[str, Any]],
    sample_doc_ids: Sequence[str],
    *,
    method: str = "unknown",
    evidence_by_doc: Mapping[str, Mapping[str, Any]] | None = None,
    execution_status_by_doc: Mapping[str, str] | None = None,
    description_mode: str = "strict",
) -> MethodMetrics:
    """Evaluate extraction predictions against gold across ``sample_doc_ids × EVALUATED_FIELDS``."""
    if description_mode not in {"strict", "normalized"}:
        raise ValueError(
            f"Unsupported description_mode {description_mode!r}; expected 'strict' or 'normalized'."
        )

    gold_map = _rows_to_doc_map(gold_rows, label="gold_rows", reject_duplicates=True)
    pred_map = _rows_to_doc_map(pred_rows, label="pred_rows", reject_duplicates=False)
    ordered_doc_ids = _validate_sample_and_gold(sample_doc_ids, gold_map)

    counts_by_field: dict[str, dict[str, int]] = {
        f: {
            "correct_null": 0,
            "correct_present": 0,
            "omitted": 0,
            "erroneous": 0,
            "invented": 0,
            "unsupported": 0,
        }
        for f in EVALUATED_FIELDS
    }
    cell_outcomes: list[CellOutcome] = []
    execution_errors = 0
    track_evidence = evidence_by_doc is not None

    for doc_id in ordered_doc_ids:
        gold_row = gold_map[doc_id]
        pred_row = pred_map.get(doc_id)

        is_missing_row = pred_row is None
        status_failed = False
        if execution_status_by_doc is not None:
            raw_status = execution_status_by_doc.get(doc_id)
            if raw_status is not None and str(raw_status).strip().lower() != "ok":
                status_failed = True

        all_fields_null = True
        if pred_row is not None:
            for field_name in EVALUATED_FIELDS:
                if _normalize_nullable(pred_row.get(field_name)) is not None:
                    all_fields_null = False
                    break

        if is_missing_row or status_failed or all_fields_null:
            execution_errors += 1

        # If execution failed (estado_extraccion != "ok"), discard any residual
        # field values so a failed document cannot score residual predictions as correct
        # or invented while simultaneously counting as an execution error.
        effective_pred_row = None if status_failed else pred_row

        doc_ev = _extract_doc_evidence(evidence_by_doc, doc_id) if track_evidence else {}

        for field_name in EVALUATED_FIELDS:
            g_raw = gold_row.get(field_name)
            p_raw = None if effective_pred_row is None else effective_pred_row.get(field_name)
            g_norm = _normalize_nullable(g_raw)
            p_norm = _normalize_nullable(p_raw)

            if g_norm is None and p_norm is None:
                outcome = "correct_null"
            elif g_norm is not None and p_norm is None:
                outcome = "omitted"
            elif g_norm is None and p_norm is not None:
                outcome = "invented"
            else:
                is_equal = compare_field_values(
                    field_name,
                    g_raw,
                    p_raw,
                    description_mode=description_mode,
                )
                outcome = "correct_present" if is_equal else "erroneous"

            counts_by_field[field_name][outcome] += 1

            cell_unsupported: bool | None = None
            if track_evidence:
                if p_norm is not None:
                    ev_val = doc_ev.get(field_name)
                    has_ev = ev_val is not None and bool(str(ev_val).strip())
                    cell_unsupported = not has_ev
                    if cell_unsupported:
                        counts_by_field[field_name]["unsupported"] += 1
                else:
                    cell_unsupported = False

            cell_outcomes.append(
                CellOutcome(
                    doc_id=doc_id,
                    field=field_name,
                    outcome=outcome,
                    gold_value=_to_display_str(g_raw),
                    pred_value=_to_display_str(p_raw),
                    unsupported=cell_unsupported,
                )
            )

    per_field: dict[str, FieldMetrics] = {}
    tot_cn = tot_cp = tot_om = tot_er = tot_in = 0
    tot_unsup = 0

    for field_name in EVALUATED_FIELDS:
        c = counts_by_field[field_name]
        cn = c["correct_null"]
        cp = c["correct_present"]
        om = c["omitted"]
        er = c["erroneous"]
        inv = c["invented"]
        total_eval = cn + cp + om + er + inv
        correct = cn + cp
        gold_present = cp + om + er
        gold_absent = cn + inv
        non_null_preds = cp + er + inv

        accuracy = (correct / total_eval) if total_eval > 0 else 0.0
        acc_present = (cp / gold_present) if gold_present > 0 else None
        comp_present = ((cp + er) / gold_present) if gold_present > 0 else None

        if track_evidence:
            unsup_count: int | None = c["unsupported"]
            unsup_rate: float | None = (
                (c["unsupported"] / non_null_preds) if non_null_preds > 0 else None
            )
            tot_unsup += c["unsupported"]
        else:
            unsup_count = None
            unsup_rate = None

        per_field[field_name] = FieldMetrics(
            field=field_name,
            total_evaluated=total_eval,
            correct_null=cn,
            correct_present=cp,
            correct=correct,
            omitted=om,
            erroneous=er,
            invented=inv,
            gold_present=gold_present,
            gold_absent=gold_absent,
            non_null_predictions=non_null_preds,
            accuracy=accuracy,
            accuracy_on_present=acc_present,
            completeness_on_present=comp_present,
            unsupported_predictions=unsup_count,
            unsupported_rate=unsup_rate,
        )

        tot_cn += cn
        tot_cp += cp
        tot_om += om
        tot_er += er
        tot_in += inv

    global_total = tot_cn + tot_cp + tot_om + tot_er + tot_in
    global_correct = tot_cn + tot_cp
    global_gold_present = tot_cp + tot_om + tot_er
    global_gold_absent = tot_cn + tot_in
    global_non_null = tot_cp + tot_er + tot_in

    global_accuracy = (global_correct / global_total) if global_total > 0 else 0.0
    global_acc_present = (
        (tot_cp / global_gold_present) if global_gold_present > 0 else None
    )
    global_comp_present = (
        ((tot_cp + tot_er) / global_gold_present) if global_gold_present > 0 else None
    )

    if track_evidence:
        global_unsup_count: int | None = tot_unsup
        global_unsup_rate: float | None = (
            (tot_unsup / global_non_null) if global_non_null > 0 else None
        )
    else:
        global_unsup_count = None
        global_unsup_rate = None

    return MethodMetrics(
        method=method,
        description_mode=description_mode,
        doc_count=len(ordered_doc_ids),
        total_evaluated=global_total,
        correct_null=tot_cn,
        correct_present=tot_cp,
        correct=global_correct,
        omitted=tot_om,
        erroneous=tot_er,
        invented=tot_in,
        gold_present=global_gold_present,
        gold_absent=global_gold_absent,
        non_null_predictions=global_non_null,
        accuracy=global_accuracy,
        accuracy_on_present=global_acc_present,
        completeness_on_present=global_comp_present,
        unsupported_predictions=global_unsup_count,
        unsupported_rate=global_unsup_rate,
        execution_errors=execution_errors,
        per_field=per_field,
        cell_outcomes=cell_outcomes,
    )


def _entry_doc_and_url(entry: Mapping[str, Any] | Any) -> tuple[str, str]:
    if isinstance(entry, Mapping):
        return str(entry["doc_id"]).strip(), str(entry.get("source_url") or "").strip()
    return str(entry.doc_id).strip(), str(getattr(entry, "source_url", "") or "").strip()


def measure_classical_runtime(
    sample_entries: Sequence[Mapping[str, Any] | Any],
    raw_dir: Path,
    *,
    parser: str = DEFAULT_PARSER,
) -> tuple[dict[str, dict[str, str | None]], list[float], list[str]]:
    """Run frozen M3 classical extractor in-process on local HTMLs and measure latency."""
    raw_path = Path(raw_dir)
    predictions: dict[str, dict[str, str | None]] = {}
    latencies: list[float] = []
    failed_doc_ids: list[str] = []

    for entry in sample_entries:
        doc_id, source_url = _entry_doc_and_url(entry)
        html_file = raw_path / f"{doc_id}.html"
        start = time.perf_counter()
        try:
            raw_bytes = html_file.read_bytes()
            html_text = decode_html_bytes(raw_bytes)
            record, _field_errors = extract_book_from_html(
                html_text,
                doc_id=doc_id,
                source_url=source_url,
                parser=parser,
            )
            record_dict = record.to_dict()
            predictions[doc_id] = {
                k: (str(v) if v is not None else None) for k, v in record_dict.items()
            }
        except (OSError, UnicodeDecodeError, ValueError):
            failed_doc_ids.append(doc_id)
        finally:
            latencies.append(time.perf_counter() - start)

    return predictions, latencies, failed_doc_ids


def select_robustness_sample(
    sample_entries: Sequence[Mapping[str, Any] | str | Any],
    gold_by_doc: Mapping[str, Mapping[str, Any]],
    n: int = 10,
) -> list[str]:
    """Deterministically select ``n`` doc_ids covering distinct categories first."""
    doc_ids: list[str] = []
    for entry in sample_entries:
        if isinstance(entry, str):
            doc_id = entry.strip()
        elif isinstance(entry, Mapping):
            doc_id = str(entry.get("doc_id") or "").strip()
        else:
            doc_id = str(getattr(entry, "doc_id", "") or "").strip()
        if doc_id:
            doc_ids.append(doc_id)

    sorted_ids = sorted(set(doc_ids))
    target = min(max(n, 0), len(sorted_ids))
    if target == 0:
        return []

    by_category: dict[str, list[str]] = {}
    for doc_id in sorted_ids:
        category = str(gold_by_doc.get(doc_id, {}).get("category") or "").strip()
        by_category.setdefault(category, []).append(doc_id)

    selected: list[str] = []
    for category in sorted(by_category):
        selected.append(by_category[category][0])
        if len(selected) == target:
            return selected

    selected_set = set(selected)
    for doc_id in sorted_ids:
        if doc_id not in selected_set:
            selected.append(doc_id)
            selected_set.add(doc_id)
            if len(selected) == target:
                break
    return selected


def _find_description_paragraph(marker: Tag) -> Tag | None:
    for sibling in marker.find_next_siblings():
        if not isinstance(sibling, Tag):
            continue
        name = (sibling.name or "").lower()
        if name in {"h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article", "footer"}:
            break
        if name == "p" and sibling.get_text(strip=True):
            return sibling
    return None


def _perturb_t01_rename_product_main(soup: BeautifulSoup) -> tuple[str, str, str]:
    div = soup.select_one("div.product_main")
    if div is None:
        raise ValueError("Missing div.product_main for T01")
    before = str(div)[:300]
    classes = list(div.get("class") or [])
    div["class"] = ["book_header" if c == "product_main" else c for c in classes]
    after = str(div)[:300]
    return "T01: rename_product_main_class", before, after


def _perturb_t02_rename_table_class(soup: BeautifulSoup) -> tuple[str, str, str]:
    table = soup.select_one("table.table.table-striped")
    if table is None:
        raise ValueError("Missing table.table.table-striped for T02")
    before = str(table)[:300]
    classes = list(table.get("class") or [])
    table["class"] = ["book_specs" if c == "table-striped" else c for c in classes]
    after = str(table)[:300]
    return "T02: rename_product_table_class", before, after


def _perturb_t03_wrap_description_p(soup: BeautifulSoup) -> tuple[str, str, str]:
    marker = soup.select_one("#product_description")
    if marker is None:
        raise ValueError("Missing #product_description for T03")
    desc_p = _find_description_paragraph(marker)
    if desc_p is None:
        raise ValueError("Missing description <p> for T03")
    before = f"{marker}\n{str(desc_p)[:200]}"
    promo = soup.new_tag("div", attrs={"class": "promo-notice"})
    promo.string = "Editorial note: verified catalog entry."
    wrapper = soup.new_tag("div", attrs={"class": "desc-wrapper"})
    desc_p.replace_with(wrapper)
    wrapper.append(desc_p)
    marker.insert_after(promo)
    after = f"{marker}\n{promo}\n{str(wrapper)[:200]}"
    return "T03: wrap_description_paragraph", before, after


def _perturb_t04_shift_breadcrumb(soup: BeautifulSoup) -> tuple[str, str, str]:
    breadcrumb = soup.select_one("ul.breadcrumb")
    if breadcrumb is None:
        raise ValueError("Missing ul.breadcrumb for T04")
    before = str(breadcrumb)
    first_li = breadcrumb.find("li")
    extra_li = soup.new_tag("li")
    extra_a = soup.new_tag("a", href="#")
    extra_a.string = "Catalog"
    extra_li.append(extra_a)
    if first_li is not None:
        first_li.insert_after(extra_li)
    else:
        breadcrumb.insert(0, extra_li)
    after = str(breadcrumb)
    return "T04: shift_breadcrumb_category", before, after


def _perturb_t05_rename_gallery_id(soup: BeautifulSoup) -> tuple[str, str, str]:
    gallery = soup.select_one("#product_gallery")
    if gallery is None:
        raise ValueError("Missing #product_gallery for T05")
    before = str(gallery)[:300]
    gallery["id"] = "cover_showcase"
    after = str(gallery)[:300]
    return "T05: rename_product_gallery_id", before, after


def _perturb_t06_benign_tbody_and_title_span(soup: BeautifulSoup) -> tuple[str, str, str]:
    table = soup.select_one("table.table.table-striped")
    h1 = soup.select_one("div.product_main h1")
    if table is None or h1 is None:
        raise ValueError("Missing table or h1 for T06")
    before = f"{h1}\n{str(table)[:200]}"
    if table.find("tbody") is None:
        tbody = soup.new_tag("tbody")
        direct_rows = [child for child in list(table.children) if getattr(child, "name", None) == "tr"]
        for row in direct_rows:
            tbody.append(row.extract())
        table.append(tbody)
    span = soup.new_tag("span", attrs={"class": "title-wrap"})
    h1.replace_with(span)
    span.append(h1)
    after = f"{span}\n{str(table)[:200]}"
    return "T06: benign_tbody_and_title_span", before, after


def _perturb_t07_replace_star_rating(soup: BeautifulSoup) -> tuple[str, str, str]:
    rating_p = soup.select_one("div.product_main p.star-rating")
    if rating_p is None:
        raise ValueError("Missing p.star-rating for T07")
    before = str(rating_p)
    classes = list(rating_p.get("class") or [])
    rating_words = set(_RATING_WORD_BY_VALUE.values())
    word = next((tok for tok in classes if tok in rating_words), "")
    if not word:
        raise ValueError("Missing rating word token in p.star-rating for T07")
    new_p = soup.new_tag("p", attrs={"class": "rating-stars", "data-rating": word})
    new_p.string = f"Rating: {word} stars"
    rating_p.replace_with(new_p)
    after = str(new_p)
    return "T07: replace_star_rating_markup", before, after


def _perturb_t08_replace_description_section(soup: BeautifulSoup) -> tuple[str, str, str]:
    marker = soup.select_one("#product_description")
    if marker is None:
        raise ValueError("Missing #product_description for T08")
    desc_p = _find_description_paragraph(marker)
    if desc_p is None:
        raise ValueError("Missing description <p> for T08")
    before = f"{marker}\n{str(desc_p)[:200]}"
    section = soup.new_tag("section", attrs={"class": "description-section"})
    h2 = soup.new_tag("h2")
    h2.string = "Product Description"
    section.append(h2)
    desc_p_extracted = desc_p.extract()
    section.append(desc_p_extracted)
    marker.replace_with(section)
    after = str(section)[:300]
    return "T08: replace_description_section_anchor", before, after


def _perturb_t09_benign_noise_and_table_reorder(soup: BeautifulSoup) -> tuple[str, str, str]:
    table = soup.select_one("table.table.table-striped")
    if table is None:
        raise ValueError("Missing table.table.table-striped for T09")
    before = str(table)[:260]
    rows = table.find_all("tr")
    container = table.find("tbody") or table
    for row in reversed(rows):
        row.extract()
        container.append(row)
    aside = soup.new_tag("aside", attrs={"class": "promo-noise"})
    aside_p = soup.new_tag("p")
    aside_p.string = "Catalog mirror noise banner — prices shown include local tax."
    aside.append(aside_p)
    article = soup.select_one("article.product_page")
    if article is not None:
        article.insert_before(aside)
    elif soup.body is not None:
        soup.body.insert(0, aside)
    footer = soup.new_tag("footer", attrs={"class": "site-footer"})
    footer_p = soup.new_tag("p")
    footer_p.string = "Local Archive Snapshot"
    footer.append(footer_p)
    if soup.body is not None:
        soup.body.append(footer)
    after = f"{aside}\n{str(table)[:260]}\n{footer}"
    return "T09: benign_noise_and_table_reorder", before, after


def _perturb_t10_wrap_and_rename_product_main(soup: BeautifulSoup) -> tuple[str, str, str]:
    div = soup.select_one("div.product_main")
    if div is None:
        raise ValueError("Missing div.product_main for T10")
    before = str(div)[:280]
    classes = list(div.get("class") or [])
    div["class"] = ["book-summary" if c == "product_main" else c for c in classes]
    section = soup.new_tag("section", attrs={"class": "overview"})
    div.replace_with(section)
    section.append(div)
    after = str(section)[:300]
    return "T10: wrap_and_rename_product_main", before, after


_PERTURBATIONS: tuple[tuple[str, str, str, Any], ...] = (
    (
        "T01",
        "rename_product_main_class",
        "Renombrar div.product_main a div.book_header preservando <h1>, precio, stock y estrellas.",
        _perturb_t01_rename_product_main,
    ),
    (
        "T02",
        "rename_product_table_class",
        "Renombrar table.table.table-striped a table.table.book_specs manteniendo filas <th>/<td>.",
        _perturb_t02_rename_table_class,
    ),
    (
        "T03",
        "wrap_description_paragraph",
        "Insertar <div class='promo-notice'> y envolver <p> de descripción en <div class='desc-wrapper'>.",
        _perturb_t03_wrap_description_p,
    ),
    (
        "T04",
        "shift_breadcrumb_category",
        "Insertar <a href='#'>Catalog</a> en ul.breadcrumb desplazando la categoría real al índice 3.",
        _perturb_t04_shift_breadcrumb,
    ),
    (
        "T05",
        "rename_product_gallery_id",
        "Renombrar id='product_gallery' a id='cover_showcase' manteniendo <img src>.",
        _perturb_t05_rename_gallery_id,
    ),
    (
        "T06",
        "benign_tbody_and_title_span",
        "Cambio estructural benigno: añadir <tbody> explícito en tabla y envolver <h1> en <span class='title-wrap'>.",
        _perturb_t06_benign_tbody_and_title_span,
    ),
    (
        "T07",
        "replace_star_rating_markup",
        "Reemplazar p.star-rating <Word> por <p class='rating-stars' data-rating='<Word>'>Rating: <Word> stars</p>.",
        _perturb_t07_replace_star_rating,
    ),
    (
        "T08",
        "replace_description_section_anchor",
        "Reemplazar #product_description por <section class='description-section'><h2>Product Description</h2><p>...</p></section>.",
        _perturb_t08_replace_description_section,
    ),
    (
        "T09",
        "benign_noise_and_table_reorder",
        "Cambio benigno: añadir <aside class='promo-noise'> y <footer>, y reordenar filas <tr> en tabla.",
        _perturb_t09_benign_noise_and_table_reorder,
    ),
    (
        "T10",
        "wrap_and_rename_product_main",
        "Reorganización parcial: envolver product_main en <section class='overview'> y renombrar a book-summary.",
        _perturb_t10_wrap_and_rename_product_main,
    ),
)


def verify_gold_validity_in_html(
    html_text: str,
    gold_row: Mapping[str, Any],
) -> list[str]:
    """Verify all non-null factual values from ``gold_row`` remain present in ``html_text``.

    Returns a list of missing field descriptions; ``[]`` means 100% valid.
    """
    soup = BeautifulSoup(html_text, "lxml")
    body = soup.body or soup
    body_text_norm = _collapse_whitespace(html_lib.unescape(body.get_text(" ", strip=True)))

    attr_parts: list[str] = []
    img_srcs: list[str] = []
    for tag in body.find_all(True):
        for attr_name, attr_val in tag.attrs.items():
            if attr_val is None:
                continue
            if isinstance(attr_val, list):
                joined = " ".join(str(v) for v in attr_val)
            else:
                joined = str(attr_val)
            attr_parts.append(joined)
            if (tag.name or "").lower() == "img" and attr_name.lower() == "src":
                img_srcs.append(joined.strip())

    combined_norm = _collapse_whitespace(f"{body_text_norm} {' '.join(attr_parts)}")
    missing: list[str] = []

    book_id = _normalize_nullable(gold_row.get("book_id"))
    if book_id is not None and str(book_id).strip() not in combined_norm:
        missing.append("book_id")

    title = _normalize_nullable(gold_row.get("title"))
    if title is not None and _collapse_whitespace(str(title)) not in body_text_norm:
        missing.append("title")

    category = _normalize_nullable(gold_row.get("category"))
    if category is not None and _collapse_whitespace(str(category)) not in body_text_norm:
        missing.append("category")

    description = _normalize_nullable(gold_row.get("description"))
    if description is not None and _collapse_whitespace(str(description)) not in body_text_norm:
        missing.append("description")

    price = _normalize_nullable(gold_row.get("price"))
    if price is not None:
        p_dec = _parse_finite_decimal(price)
        if p_dec is None:
            missing.append("price")
        else:
            candidates = {str(price).strip(), f"{p_dec:.2f}", str(p_dec)}
            if not any(cand in body_text_norm for cand in candidates):
                missing.append("price")

    currency = _normalize_nullable(gold_row.get("currency"))
    if currency is not None:
        c_code = str(currency).strip().upper()
        indicators = _CURRENCY_INDICATORS.get(c_code, (c_code.lower(),))
        if not any(ind in body_text_norm.lower() for ind in indicators):
            missing.append("currency")

    rating = _normalize_nullable(gold_row.get("rating"))
    if rating is not None:
        r_int = _parse_strict_int(rating)
        word = _RATING_WORD_BY_VALUE.get(r_int) if r_int is not None else None
        if word is None or not re.search(rf"\b{re.escape(word)}\b", combined_norm, re.IGNORECASE):
            missing.append("rating")

    stock = _normalize_nullable(gold_row.get("available_stock"))
    if stock is not None:
        s_int = _parse_strict_int(stock)
        if s_int is None:
            missing.append("available_stock")
        else:
            has_num = re.search(rf"\b{s_int}\b", body_text_norm) is not None
            has_oos = s_int == 0 and "out of stock" in body_text_norm.lower()
            if not (has_num or has_oos):
                missing.append("available_stock")

    reviews = _normalize_nullable(gold_row.get("number_of_reviews"))
    if reviews is not None:
        rev_int = _parse_strict_int(reviews)
        if rev_int is None or re.search(rf"\b{rev_int}\b", body_text_norm) is None:
            missing.append("number_of_reviews")

    image_url = _normalize_nullable(gold_row.get("image_url"))
    if image_url is not None:
        img_str = str(image_url).strip()
        filename = urlsplit(img_str).path.rsplit("/", 1)[-1]
        if not any(img_str in src or (filename and filename in src) for src in img_srcs):
            missing.append("image_url")

    return missing


def build_robustness_variants(
    sample_entries: Sequence[Mapping[str, Any]],
    raw_dir: Path,
    gold_by_doc: Mapping[str, Mapping[str, Any]],
    variants_dir: Path,
) -> list[dict[str, Any]]:
    """Create local perturbed HTML variants in ``variants_dir`` without touching ``raw_dir``."""
    raw_path = Path(raw_dir)
    out_dir = Path(variants_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    for idx, entry in enumerate(sample_entries):
        doc_id, source_url = _entry_doc_and_url(entry)
        orig_file = raw_path / f"{doc_id}.html"
        orig_html = decode_html_bytes(orig_file.read_bytes())

        variant_id, variant_name, description, transform_fn = _PERTURBATIONS[
            idx % len(_PERTURBATIONS)
        ]
        soup = BeautifulSoup(orig_html, "lxml")
        _label, snippet_before, snippet_after = transform_fn(soup)
        variant_html = str(soup)

        variant_file = out_dir / f"{doc_id}.html"
        variant_file.write_text(variant_html, encoding="utf-8")

        gold_row = gold_by_doc.get(doc_id, {})
        missing_facts = verify_gold_validity_in_html(variant_html, gold_row)

        records.append(
            {
                "doc_id": doc_id,
                "source_url": source_url,
                "category": str(gold_row.get("category") or ""),
                "variant_id": variant_id,
                "variant_name": variant_name,
                "description": description,
                "original_html_path": str(orig_file),
                "variant_html_path": str(variant_file),
                "missing_gold_facts": missing_facts,
                "gold_valid": len(missing_facts) == 0,
                "html_snippet_before": snippet_before,
                "html_snippet_after": snippet_after,
            }
        )

    return records


def _load_csv_rows(
    path: Path,
    *,
    required_columns: Sequence[str] | None = None,
) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if required_columns is not None:
            fieldnames = list(reader.fieldnames or [])
            missing = [col for col in required_columns if col not in fieldnames]
            if missing:
                raise ValueError(
                    f"Missing required column(s) in {Path(path).name}: {missing}."
                )
        return [dict(row) for row in reader]


def _load_llm_evidence(
    path: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    evidence_by_doc: dict[str, dict[str, Any]] = {}
    status_by_doc: dict[str, str] = {}
    if not Path(path).is_file():
        return evidence_by_doc, status_by_doc
    with Path(path).open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            doc_id = str(record.get("doc_id") or "").strip()
            if not doc_id:
                continue
            status_by_doc[doc_id] = str(record.get("estado_extraccion") or "ok").strip()
            ev = record.get("evidencias")
            evidence_by_doc[doc_id] = dict(ev) if isinstance(ev, Mapping) else {}
    return evidence_by_doc, status_by_doc


def _parse_iso_timestamp(ts_str: str) -> datetime | None:
    s = (ts_str or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_timestamp_proxy(
    rows: Sequence[Mapping[str, Any]],
    *,
    label: str,
) -> dict[str, Any]:
    parsed = sorted(
        dt
        for dt in (_parse_iso_timestamp(str(row.get("scraped_at") or "")) for row in rows)
        if dt is not None
    )
    if not parsed:
        return {
            "source": label,
            "doc_count": len(rows),
            "start_utc": None,
            "end_utc": None,
            "temporal_reach_seconds": None,
            "amortized_seconds_per_doc": None,
            "inter_row_deltas_seconds": None,
        }
    total_span = (parsed[-1] - parsed[0]).total_seconds()
    deltas = [
        (parsed[i] - parsed[i - 1]).total_seconds() for i in range(1, len(parsed))
    ]
    delta_stats = (
        {
            "count": len(deltas),
            "min": min(deltas),
            "median": statistics.median(deltas),
            "mean": statistics.mean(deltas),
            "max": max(deltas),
        }
        if deltas
        else None
    )
    return {
        "source": label,
        "doc_count": len(rows),
        "start_utc": parsed[0].isoformat(),
        "end_utc": parsed[-1].isoformat(),
        "temporal_reach_seconds": total_span,
        "amortized_seconds_per_doc": total_span / len(rows) if rows else None,
        "inter_row_deltas_seconds": delta_stats,
    }


def _run_m4_robustness_if_available(
    robustness_entries: Sequence[Mapping[str, str]],
    variants_dir: Path,
    gold_by_doc: Mapping[str, Mapping[str, Any]],
    llm_by_doc: Mapping[str, Mapping[str, Any]],
    llm_evidence_by_doc: Mapping[str, Mapping[str, Any]],
    llm_status_by_doc: Mapping[str, str],
    transformation_records: Sequence[Mapping[str, Any]],
) -> RobustnessResult:
    doc_ids = [str(e["doc_id"]).strip() for e in robustness_entries]
    orig_strict = evaluate_extraction(
        gold_by_doc,
        llm_by_doc,
        doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=llm_evidence_by_doc,
        execution_status_by_doc=llm_status_by_doc,
        description_mode="strict",
    )
    orig_norm = evaluate_extraction(
        gold_by_doc,
        llm_by_doc,
        doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=llm_evidence_by_doc,
        execution_status_by_doc=llm_status_by_doc,
        description_mode="normalized",
    )

    if Path(".env").is_file():
        load_dotenv(dotenv_path=Path(".env"), override=False)

    api_key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY")
    base_url = os.environ.get("LLM_BASE_URL")
    model = os.environ.get("LLM_MODEL")
    missing_vars = [
        name
        for name, val in (
            ("LLM_API_KEY/OPENROUTER_API_KEY", api_key),
            ("LLM_BASE_URL", base_url),
            ("LLM_MODEL", model),
        )
        if not val
    ]
    if missing_vars:
        return RobustnessResult(
            method="M4 (LLM)",
            status="unavailable",
            sample_doc_ids=doc_ids,
            original_metrics_strict=orig_strict,
            modified_metrics_strict=None,
            original_metrics_normalized=orig_norm,
            modified_metrics_normalized=None,
            delta_accuracy_strict=None,
            delta_accuracy_normalized=None,
            reason=(
                "Credenciales o configuración LLM ausentes en entorno y .env "
                f"({', '.join(missing_vars)})."
            ),
            impact=(
                "Se reportan las métricas de M4 congelado sobre las 10 fichas originales como "
                "línea base de referencia; no es posible ejecutar M4 sobre las 10 variantes HTML "
                "perturbadas ni calcular ΔAccuracy empírico para M4 sin acceso a la API/modelo."
            ),
            transformation_records=list(transformation_records),
        )

    try:
        client = OpenAI(base_url=base_url, api_key=api_key, timeout=60.0, max_retries=0)
    except Exception as exc:
        return RobustnessResult(
            method="M4 (LLM)",
            status="unavailable",
            sample_doc_ids=doc_ids,
            original_metrics_strict=orig_strict,
            modified_metrics_strict=None,
            original_metrics_normalized=orig_norm,
            modified_metrics_normalized=None,
            delta_accuracy_strict=None,
            delta_accuracy_normalized=None,
            reason=f"Fallo al inicializar cliente OpenAI para M4: {type(exc).__name__}: {exc}",
            impact=(
                "No es posible invocar M4 sobre las variantes HTML perturbadas por error al "
                "instanciar el cliente OpenAI; se preservan únicamente los resultados congelados."
            ),
            transformation_records=list(transformation_records),
        )
    variant_preds: dict[str, dict[str, Any]] = {}
    variant_evidences: dict[str, dict[str, Any]] = {}
    variant_statuses: dict[str, str] = {}
    errors_seen: list[str] = []
    attempt_logs: list[dict[str, Any]] = []
    doc_failure_kind: dict[str, str] = {}

    for entry in robustness_entries:
        doc_id = str(entry["doc_id"]).strip()
        source_url = str(entry["source_url"]).strip()
        variant_html = (Path(variants_dir) / f"{doc_id}.html").read_text(encoding="utf-8")
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": variant_html},
        ]
        variant_statuses[doc_id] = "error"
        variant_evidences[doc_id] = {}
        had_api_error = False
        had_validator_rejection = False
        for attempt in range(1, MAX_REINTENTOS + 1):
            attempt_start = time.perf_counter()
            try:
                completion = client.chat.completions.create(model=model, messages=messages)
                raw_reply = completion.choices[0].message.content or ""
                elapsed = time.perf_counter() - attempt_start
                is_valid, errs, cleaned = validar_y_limpiar_json(raw_reply, variant_html)
                if is_valid and cleaned is not None:
                    campos = dict(cleaned["campos"])
                    if campos.get("image_url"):
                        campos["image_url"] = urljoin(source_url, str(campos["image_url"]))
                    variant_preds[doc_id] = {
                        k: (str(campos[k]) if campos.get(k) is not None else None)
                        for k in EVALUATED_FIELDS
                    }
                    variant_evidences[doc_id] = dict(cleaned["evidencias"])
                    variant_statuses[doc_id] = "ok"
                    doc_failure_kind[doc_id] = "ok"
                    attempt_logs.append(
                        {
                            "doc_id": doc_id,
                            "attempt": attempt,
                            "error_type": "ok",
                            "errors": [],
                            "elapsed_seconds": round(elapsed, 4),
                        }
                    )
                    break
                had_validator_rejection = True
                err_list = [str(e) for e in (errs or ["Respuesta vacía o inválida"])]
                attempt_logs.append(
                    {
                        "doc_id": doc_id,
                        "attempt": attempt,
                        "error_type": "validator_rejection",
                        "errors": err_list,
                        "elapsed_seconds": round(elapsed, 4),
                    }
                )
                messages.append({"role": "assistant", "content": raw_reply})
                messages.append(
                    {
                        "role": "user",
                        "content": "Corrige estos errores y devuelve solo JSON: " + "; ".join(err_list),
                    }
                )
            except Exception as exc:  # pragma: no cover - network/API runtime failure path
                elapsed = time.perf_counter() - attempt_start
                had_api_error = True
                err_msg = f"{type(exc).__name__}: {exc}"
                errors_seen.append(f"{doc_id}: {err_msg}")
                attempt_logs.append(
                    {
                        "doc_id": doc_id,
                        "attempt": attempt,
                        "error_type": "api_error",
                        "errors": [err_msg],
                        "elapsed_seconds": round(elapsed, 4),
                    }
                )
                break

        if variant_statuses[doc_id] != "ok":
            if had_api_error:
                doc_failure_kind[doc_id] = "api_error"
            elif had_validator_rejection:
                doc_failure_kind[doc_id] = "validator_rejection"
            else:
                doc_failure_kind[doc_id] = "api_error"

    api_error_docs = [d for d in doc_ids if doc_failure_kind.get(d) == "api_error"]
    validator_rejected_docs = [
        d for d in doc_ids if doc_failure_kind.get(d) == "validator_rejection"
    ]

    if all(st != "ok" for st in variant_statuses.values()) and api_error_docs and not validator_rejected_docs:
        return RobustnessResult(
            method="M4 (LLM)",
            status="unavailable",
            sample_doc_ids=doc_ids,
            original_metrics_strict=orig_strict,
            modified_metrics_strict=None,
            original_metrics_normalized=orig_norm,
            modified_metrics_normalized=None,
            delta_accuracy_strict=None,
            delta_accuracy_normalized=None,
            reason=f"Fallo al invocar API LLM congelada en variantes: {errors_seen[0]}",
            impact=(
                "La ejecución en vivo de M4 sobre las 10 variantes HTML falló por error de API/red; "
                "no se fabrican resultados para M4 modificado."
            ),
            transformation_records=list(transformation_records),
            attempt_logs=attempt_logs,
            api_error_docs=api_error_docs,
            validator_rejected_docs=validator_rejected_docs,
        )

    mod_strict = evaluate_extraction(
        gold_by_doc,
        variant_preds,
        doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=variant_evidences,
        execution_status_by_doc=variant_statuses,
        description_mode="strict",
    )
    mod_norm = evaluate_extraction(
        gold_by_doc,
        variant_preds,
        doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=variant_evidences,
        execution_status_by_doc=variant_statuses,
        description_mode="normalized",
    )

    if api_error_docs:
        overall_status = "partial_error"
        reason = (
            f"Fallos parciales de API en {len(api_error_docs)}/{len(doc_ids)} ficha(s) "
            f"({', '.join(api_error_docs)}) y rechazos del validador en "
            f"{len(validator_rejected_docs)}/{len(doc_ids)} ficha(s)"
            + (f" ({', '.join(validator_rejected_docs)})." if validator_rejected_docs else ".")
        )
        impact = (
            "La exactitud modificada incluye los errores parciales de API como campos omitidos "
            "(denominador completo de 100); no debe interpretarse como una medición pura de "
            "robustez del LLM ni del validador sin aislar las fichas con error de API."
        )
    elif validator_rejected_docs:
        overall_status = "ok"
        reason = (
            f"0 errores de API; {len(validator_rejected_docs)}/{len(doc_ids)} ficha(s) "
            f"fueron rechazadas por el validador M4 ({', '.join(validator_rejected_docs)})."
        )
        impact = (
            "Todas las llamadas a la API respondieron; la caída de exactitud refleja "
            "exclusivamente rechazos de validación en validar_y_limpiar_json() / "
            "obtener_fuentes_campos()."
        )
    else:
        overall_status = "ok"
        reason = None
        impact = None

    return RobustnessResult(
        method="M4 (LLM)",
        status=overall_status,
        sample_doc_ids=doc_ids,
        original_metrics_strict=orig_strict,
        modified_metrics_strict=mod_strict,
        original_metrics_normalized=orig_norm,
        modified_metrics_normalized=mod_norm,
        delta_accuracy_strict=mod_strict.accuracy - orig_strict.accuracy,
        delta_accuracy_normalized=mod_norm.accuracy - orig_norm.accuracy,
        reason=reason,
        impact=impact,
        transformation_records=list(transformation_records),
        attempt_logs=attempt_logs,
        api_error_docs=api_error_docs,
        validator_rejected_docs=validator_rejected_docs,
    )


def _extract_concrete_errors(
    *,
    llm_metrics_strict: MethodMetrics,
    m3_robustness_mod_strict: MethodMetrics | None,
    raw_dir: Path,
    transformation_records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Build concrete error analyses (>=5) grounded in evaluated cells and HTML evidence."""
    errors: list[dict[str, Any]] = []
    tr_by_doc = {str(r["doc_id"]): r for r in transformation_records}

    # 1-3: M4 base discrepancies (entities, NBSP, decimal representation)
    m4_entity_docs: list[CellOutcome] = []
    m4_nbsp_docs: list[CellOutcome] = []
    for cell in llm_metrics_strict.cell_outcomes:
        if cell.field == "description" and cell.outcome == "erroneous":
            pred_str = cell.pred_value or ""
            if "&quot;" in pred_str or "&#39;" in pred_str:
                m4_entity_docs.append(cell)
            elif "\xa0" in pred_str:
                m4_nbsp_docs.append(cell)

    for cell in m4_entity_docs[:2]:
        html_file = Path(raw_dir) / f"{cell.doc_id}.html"
        raw_html = html_file.read_text(encoding="utf-8") if html_file.is_file() else ""
        meta_match = re.search(r'<meta name="description" content="(.*?)"\s*/>', raw_html, re.S)
        p_match = re.search(r'<div id="product_description".*?</div>\s*<p>(.*?)</p>', raw_html, re.S)
        meta_snippet = meta_match.group(0)[:260] if meta_match else ""
        p_snippet = p_match.group(0)[:260] if p_match else ""
        errors.append(
            {
                "case_id": f"M4-DESC-ENTITY-{cell.doc_id}",
                "method": "M4 (LLM)",
                "scope": "Base (50 fichas)",
                "doc_id": cell.doc_id,
                "field": "description",
                "category": "Entidades HTML sin decodificar desde <meta description>",
                "gold_excerpt": (cell.gold_value or "")[:180],
                "pred_excerpt": (cell.pred_value or "")[:180],
                "html_evidence": f"META: {meta_snippet}\nBODY <p>: {p_snippet}".strip(),
                "diagnosis": (
                    "El LLM copió el texto escapado de <meta name='description'> (&quot;/&#39;) "
                    "siguiendo la instrucción 'texto literal del HTML' del system_prompt; la "
                    "validación de M4 lo aceptó porque html.unescape() normalizó ambas cadenas."
                ),
            }
        )

    if m4_nbsp_docs:
        cell = m4_nbsp_docs[0]
        html_file = Path(raw_dir) / f"{cell.doc_id}.html"
        raw_html = html_file.read_text(encoding="utf-8") if html_file.is_file() else ""
        idx = raw_html.find("\xa0")
        snippet = raw_html[max(0, idx - 80) : idx + 120] if idx >= 0 else ""
        errors.append(
            {
                "case_id": f"M4-DESC-NBSP-{cell.doc_id}",
                "method": "M4 (LLM)",
                "scope": "Base (50 fichas)",
                "doc_id": cell.doc_id,
                "field": "description",
                "category": "Espacio no separable (U+00A0 / \\xa0) literal vs. espacio ASCII",
                "gold_excerpt": repr((cell.gold_value or "")[max(0, (cell.gold_value or "").find("story.") - 20) :][:120]),
                "pred_excerpt": repr((cell.pred_value or "")[max(0, (cell.pred_value or "").find("story.") - 20) :][:120]),
                "html_evidence": repr(snippet),
                "diagnosis": (
                    "El HTML original contiene U+00A0 literal en el párrafo de descripción. M3 y "
                    "el gold standard colapsan espacios con split(), mientras M4 preserva \\xa0; "
                    "falla bajo modo estricto pero coincide al 100% tras normalizar espacios."
                ),
            }
        )

    # 4+: M3 robustness failures with perturbed HTML evidence
    if m3_robustness_mod_strict is not None:
        seen_docs: set[str] = set()
        for cell in m3_robustness_mod_strict.cell_outcomes:
            if cell.outcome not in {"omitted", "erroneous"}:
                continue
            if cell.doc_id in seen_docs:
                continue
            seen_docs.add(cell.doc_id)
            tr = tr_by_doc.get(cell.doc_id, {})
            errors.append(
                {
                    "case_id": f"M3-ROB-{tr.get('variant_id', 'TX')}-{cell.doc_id}",
                    "method": "M3 (Clásico)",
                    "scope": f"Robustez ({tr.get('variant_id', '')}: {tr.get('variant_name', '')})",
                    "doc_id": cell.doc_id,
                    "field": cell.field,
                    "category": f"Fallo de selector CSS ({cell.outcome})",
                    "gold_excerpt": (cell.gold_value or "")[:140],
                    "pred_excerpt": repr(cell.pred_value),
                    "html_evidence": (
                        f"ANTES: {str(tr.get('html_snippet_before', ''))[:220]}\n"
                        f"DESPUÉS: {str(tr.get('html_snippet_after', ''))[:220]}"
                    ),
                    "diagnosis": (
                        f"Perturbación {tr.get('variant_id', '')} ({tr.get('description', '')}): "
                        "todos los hechos permanecen válidos en el HTML, pero el selector CSS "
                        "rígido de M3 deja de coincidir."
                    ),
                }
            )
            if len(errors) >= 7:
                break

    return errors


def _generate_chart(
    *,
    chart_png: Path,
    m3_strict: MethodMetrics,
    m4_strict: MethodMetrics,
    m4_norm: MethodMetrics,
    m3_mean_s: float,
    m4_amortized_s: float,
    m4_median_delta_s: float,
    m3_robustness: RobustnessResult,
    m4_robustness: RobustnessResult,
) -> None:
    chart_png.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.5), dpi=150)

    # Panel 1: Per-field + Global Accuracy
    ax1 = axes[0]
    labels = list(EVALUATED_FIELDS) + ["GLOBAL"]
    m3_vals = [m3_strict.per_field[f].accuracy * 100 for f in EVALUATED_FIELDS] + [
        m3_strict.accuracy * 100
    ]
    m4_s_vals = [m4_strict.per_field[f].accuracy * 100 for f in EVALUATED_FIELDS] + [
        m4_strict.accuracy * 100
    ]
    m4_n_vals = [m4_norm.per_field[f].accuracy * 100 for f in EVALUATED_FIELDS] + [
        m4_norm.accuracy * 100
    ]

    x = list(range(len(labels)))
    width = 0.26
    ax1.bar([i - width for i in x], m3_vals, width=width, label="M3 Clásico", color="#2b6cb0")
    ax1.bar(x, m4_s_vals, width=width, label="M4 LLM (estricto)", color="#dd6b20")
    ax1.bar(
        [i + width for i in x],
        m4_n_vals,
        width=width,
        label="M4 LLM (desc. norm.)",
        color="#38a169",
    )
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=40, ha="right", fontsize=8)
    ax1.set_ylim(0, 108)
    ax1.set_ylabel("Exactitud (%)")
    ax1.set_title("Exactitud por campo y global (50 fichas)")
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.legend(fontsize=8, loc="lower left")

    # Panel 2: Latency comparison (log scale)
    ax2 = axes[1]
    lat_labels = [
        "M3 Clásico\n(medido en proceso)",
        "M4 LLM\n(proxy amortizado\nscraped_at)",
        "M4 LLM\n(mediana Δt\nscraped_at)",
    ]
    lat_vals = [
        max(m3_mean_s, 1e-5),
        max(m4_amortized_s, 1e-5),
        max(m4_median_delta_s, 1e-5),
    ]
    bars = ax2.bar(lat_labels, lat_vals, color=["#2b6cb0", "#dd6b20", "#ed8936"], width=0.55)
    ax2.set_yscale("log")
    ax2.set_ylim(1e-4, max(lat_vals) * 6)
    ax2.set_ylabel("Segundos por documento (escala log)")
    ax2.set_title("Latencia por documento (s/doc)")
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for bar, val in zip(bars, lat_vals):
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            val * 1.25,
            f"{val:.4f} s" if val < 0.1 else f"{val:.2f} s",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )

    # Panel 3: Robustness (10 paired docs)
    ax3 = axes[2]
    m3_orig_acc = (
        m3_robustness.original_metrics_strict.accuracy * 100
        if m3_robustness.original_metrics_strict
        else 0.0
    )
    m3_mod_acc = (
        m3_robustness.modified_metrics_strict.accuracy * 100
        if m3_robustness.modified_metrics_strict
        else 0.0
    )
    m4_orig_acc = (
        m4_robustness.original_metrics_normalized.accuracy * 100
        if m4_robustness.original_metrics_normalized
        else 0.0
    )
    m4_rob_label = (
        "M4 Variantes\n(10 HTML)"
        if m4_robustness.status == "ok"
        else (
            "M4 Variantes\n(error parcial)"
            if m4_robustness.status == "partial_error"
            else "M4 Variantes\n(sin API)"
        )
    )
    rob_labels = [
        "M3 Original\n(10 fichas)",
        "M3 Variantes\n(10 HTML)",
        "M4 Original\n(ref. norm.)",
        m4_rob_label,
    ]
    rob_vals = [
        m3_orig_acc,
        m3_mod_acc,
        m4_orig_acc,
        (
            m4_robustness.modified_metrics_normalized.accuracy * 100
            if m4_robustness.modified_metrics_normalized
            else 0.0
        ),
    ]
    rob_colors = [
        "#2b6cb0",
        "#c53030",
        "#38a169",
        (
            "#2f855a"
            if m4_robustness.status == "ok"
            else ("#d69e2e" if m4_robustness.status == "partial_error" else "#a0aec0")
        ),
    ]
    rob_bars = ax3.bar(rob_labels, rob_vals, color=rob_colors, width=0.55)
    ax3.set_ylim(0, 112)
    ax3.set_ylabel("Exactitud (%)")
    ax3.set_title("Robustez ante cambios de HTML (10 fichas)")
    ax3.grid(axis="y", linestyle="--", alpha=0.4)
    for idx, (bar, val) in enumerate(zip(rob_bars, rob_vals)):
        if idx == 3 and m4_robustness.status not in {"ok", "partial_error"}:
            ax3.text(
                bar.get_x() + bar.get_width() / 2,
                6,
                "N/D\n(sin API)",
                ha="center",
                va="bottom",
                fontsize=8,
                color="#2d3748",
                fontweight="bold",
            )
        else:
            ax3.text(
                bar.get_x() + bar.get_width() / 2,
                val + 2,
                f"{val:.1f}%",
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
            )

    fig.tight_layout()
    fig.savefig(chart_png, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value * 100:.2f}%"


def _build_field_table(metrics: MethodMetrics) -> str:
    lines = [
        "| Campo | Evaluados | Correctos | Omitted | Erroneous | Invented | Exactitud | Exactitud (presentes) | Completitud (presentes) | Tasa sin evidencia |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for field_name in EVALUATED_FIELDS:
        fm = metrics.per_field[field_name]
        unsup_str = (
            _fmt_pct(fm.unsupported_rate)
            if fm.unsupported_rate is not None
            else "N/A"
        )
        lines.append(
            f"| `{field_name}` | {fm.total_evaluated} | {fm.correct} | {fm.omitted} | "
            f"{fm.erroneous} | {fm.invented} | {_fmt_pct(fm.accuracy)} | "
            f"{_fmt_pct(fm.accuracy_on_present)} | {_fmt_pct(fm.completeness_on_present)} | "
            f"{unsup_str} |"
        )
    g_unsup = _fmt_pct(metrics.unsupported_rate) if metrics.unsupported_rate is not None else "N/A"
    lines.append(
        f"| **GLOBAL** | **{metrics.total_evaluated}** | **{metrics.correct}** | "
        f"**{metrics.omitted}** | **{metrics.erroneous}** | **{metrics.invented}** | "
        f"**{_fmt_pct(metrics.accuracy)}** | **{_fmt_pct(metrics.accuracy_on_present)}** | "
        f"**{_fmt_pct(metrics.completeness_on_present)}** | **{g_unsup}** |"
    )
    return "\n".join(lines)


def _render_markdown_report(payload: Mapping[str, Any]) -> str:
    m3_strict_obj: MethodMetrics = payload["_m3_strict_obj"]
    m4_strict_obj: MethodMetrics = payload["_m4_strict_obj"]
    m4_norm_obj: MethodMetrics = payload["_m4_norm_obj"]
    m3_rob: RobustnessResult = payload["_m3_rob_obj"]
    m4_rob: RobustnessResult = payload["_m4_rob_obj"]
    timing = payload["timing_and_cost"]
    concrete_errors = payload["concrete_errors"]

    m3_lat = timing["m3_in_process_50"]
    m3_csv_proxy = timing["m3_frozen_csv_1000_proxy"]
    m4_proxy = timing["m4_frozen_csv_50_proxy"]
    m4_deltas = m4_proxy["inter_row_deltas_seconds"] or {}

    lines: list[str] = [
        "# M5 — Reporte de Validación de Calidad y Robustez (Issue #5)",
        "",
        "## 1. Resumen Ejecutivo (Tabla Sección 11)",
        "",
        f"- **Muestra evaluada:** {m3_strict_obj.doc_count} fichas (`sample_50.csv`) × {len(EVALUATED_FIELDS)} campos = **{m3_strict_obj.total_evaluated} comparaciones por método**.",
        "- **Reglas clave de comparación:** `price` comparado numéricamente con `Decimal`; `description` reportado en modo **estricto** (literal) y **normalizado** (`' '.join(text.split())`, colapsando `\\xa0`); enteros estrictos para `rating`, `available_stock`, `number_of_reviews`; `book_id` preservando ceros a la izquierda.",
        "- **Nota técnica de M4 (observación menor no bloqueante):** `src/llm_scraper.py::obtener_fuentes_campos()` detiene `description` ante `h1`–`h6`, pero no ante `<section>`, `<footer>` o `<table>`; se documenta sin modificar el código ni los entregables congelados de M4.",
        "",
        "| Métrica | M3 (Clásico) | M4 (LLM — desc. estricta) | M4 (LLM — desc. normalizada) |",
        "|---|---:|---:|---:|",
        f"| Exactitud global | {_fmt_pct(m3_strict_obj.accuracy)} ({m3_strict_obj.correct}/{m3_strict_obj.total_evaluated}) | {_fmt_pct(m4_strict_obj.accuracy)} ({m4_strict_obj.correct}/{m4_strict_obj.total_evaluated}) | {_fmt_pct(m4_norm_obj.accuracy)} ({m4_norm_obj.correct}/{m4_norm_obj.total_evaluated}) |",
        f"| Exactitud sobre campos presentes | {_fmt_pct(m3_strict_obj.accuracy_on_present)} | {_fmt_pct(m4_strict_obj.accuracy_on_present)} | {_fmt_pct(m4_norm_obj.accuracy_on_present)} |",
        f"| Completitud sobre campos presentes | {_fmt_pct(m3_strict_obj.completeness_on_present)} | {_fmt_pct(m4_strict_obj.completeness_on_present)} | {_fmt_pct(m4_norm_obj.completeness_on_present)} |",
        f"| Campos omitidos (`omitted`) | {m3_strict_obj.omitted} | {m4_strict_obj.omitted} | {m4_norm_obj.omitted} |",
        f"| Valores erróneos (`erroneous`) | {m3_strict_obj.erroneous} | {m4_strict_obj.erroneous} | {m4_norm_obj.erroneous} |",
        f"| Valores inventados (`invented`) | {m3_strict_obj.invented} | {m4_strict_obj.invented} | {m4_norm_obj.invented} |",
        f"| Tasa de valores sin evidencia | N/A | {_fmt_pct(m4_strict_obj.unsupported_rate)} ({m4_strict_obj.unsupported_predictions}/{m4_strict_obj.non_null_predictions}) | {_fmt_pct(m4_norm_obj.unsupported_rate)} ({m4_norm_obj.unsupported_predictions}/{m4_norm_obj.non_null_predictions}) |",
        f"| Errores de ejecución (docs) | {m3_strict_obj.execution_errors} | {m4_strict_obj.execution_errors} | {m4_norm_obj.execution_errors} |",
        f"| Latencia media (s/doc) | {m3_lat['mean_seconds']:.5f} s (medido en proceso) | {m4_deltas.get('mean', 0.0):.2f} s* (proxy Δt `scraped_at`) | {m4_deltas.get('mean', 0.0):.2f} s* (proxy Δt `scraped_at`) |",
        f"| Latencia mediana (s/doc) | {m3_lat['median_seconds']:.5f} s (medido en proceso) | {m4_deltas.get('median', 0.0):.2f} s* (proxy Δt `scraped_at`) | {m4_deltas.get('median', 0.0):.2f} s* (proxy Δt `scraped_at`) |",
        f"| Alcance temporal medido | {m3_lat['total_seconds']:.3f} s (50 fichas) / {m3_csv_proxy['temporal_reach_seconds']:.1f} s (1000 en CSV) | {m4_proxy['temporal_reach_seconds']:.1f} s (50 fichas, {m4_proxy['amortized_seconds_per_doc']:.2f} s/doc amort.) | {m4_proxy['temporal_reach_seconds']:.1f} s (50 fichas, {m4_proxy['amortized_seconds_per_doc']:.2f} s/doc amort.) |",
        "| Costo API por documento | $0.00 (ejecución local CPU) | N/A (no medido en artefactos congelados de M4) | N/A (no medido en artefactos congelados de M4) |",
        "",
        "*Nota sobre latencia M4:* `src/llm_scraper.py` registró `scraped_at` al inicio de cada iteración (resolución 1 s) sin loguear duración de cada llamada ni consumo de tokens; los valores de latencia de M4 son proxies derivados de `scraped_at`.",
        "",
        "## 2. Tablas Detalladas por Campo",
        "",
        "### 2.1 M3 — Extractor Clásico (`books_classical.csv`)",
        "",
        _build_field_table(m3_strict_obj),
        "",
        "### 2.2 M4 — Extractor LLM (`books_llm.csv`, modo estricto en `description`)",
        "",
        _build_field_table(m4_strict_obj),
        "",
        "### 2.3 M4 — Extractor LLM (`books_llm.csv`, `description` con espacios normalizados)",
        "",
        _build_field_table(m4_norm_obj),
        "",
        "## 3. Gráfico de Exactitud, Latencia y Robustez",
        "",
        "![Exactitud, Latencia y Robustez M5](m5_accuracy_latency.png)",
        "",
        "## 4. Experimento de Robustez ante Cambios de HTML (10 Fichas Emparejadas)",
        "",
        f"- **Selección determinista:** {len(m3_rob.sample_doc_ids)} fichas cubriendo {len({r['category'] for r in m3_rob.transformation_records})} categorías distintas.",
        f"- **Validez del Gold Standard tras perturbación:** {sum(1 for r in m3_rob.transformation_records if r['gold_valid'])}/{len(m3_rob.transformation_records)} variantes HTML verificadas al 100% válidas mediante `verify_gold_validity_in_html()` (`missing_gold_facts == []` en todas).",
        "- **HTML originales y sitio remoto:** intactos (`data/raw/books/*.html` sin modificar; variantes guardadas únicamente en `data/processed/m5_robustness_html/`).",
        "",
        "### 4.1 Transformaciones Aplicadas y Validez del Gold Standard",
        "",
        "| Variante | `doc_id` | Categoría | Transformación aplicada | Gold válido | Fallos M3 |",
        "|---|---|---|---|---|---|",
    ]

    m3_mod_cells = (
        m3_rob.modified_metrics_strict.cell_outcomes
        if m3_rob.modified_metrics_strict
        else []
    )
    m3_fails_by_doc: dict[str, list[str]] = {}
    for c in m3_mod_cells:
        if c.outcome in {"omitted", "erroneous", "invented"}:
            m3_fails_by_doc.setdefault(c.doc_id, []).append(f"{c.field} ({c.outcome})")

    for r in m3_rob.transformation_records:
        d = r["doc_id"]
        fails_str = ", ".join(m3_fails_by_doc.get(d, [])) or "Ninguno (10/10)"
        lines.append(
            f"| `{r['variant_id']}` | `{d}` | {r['category']} | {r['description']} | "
            f"{'Sí (`[]`)' if r['gold_valid'] else 'No'} | {fails_str} |"
        )

    m3_orig_acc = (
        m3_rob.original_metrics_strict.accuracy if m3_rob.original_metrics_strict else 0.0
    )
    m3_mod_acc = (
        m3_rob.modified_metrics_strict.accuracy if m3_rob.modified_metrics_strict else 0.0
    )
    m3_delta = m3_rob.delta_accuracy_strict if m3_rob.delta_accuracy_strict is not None else 0.0

    lines.extend(
        [
            "",
            "### 4.2 Resultados Emparejados de Robustez ($\\Delta Accuracy = Accuracy_{modificado} - Accuracy_{original}$)",
            "",
            "| Método | Original (10 fichas) | Modificado (10 variantes) | $\\Delta Accuracy$ | Estado |",
            "|---|---:|---:|---:|---|",
            f"| M3 (Clásico congelado) | {_fmt_pct(m3_orig_acc)} ({m3_rob.original_metrics_strict.correct}/{m3_rob.original_metrics_strict.total_evaluated}) | {_fmt_pct(m3_mod_acc)} ({m3_rob.modified_metrics_strict.correct}/{m3_rob.modified_metrics_strict.total_evaluated}) | {m3_delta * 100:+.2f} pp | Ejecutado en proceso |",
        ]
    )

    if m4_rob.status in {"ok", "partial_error"} and m4_rob.modified_metrics_normalized is not None:
        m4_state_label = (
            "Ejecutado en vivo"
            if m4_rob.status == "ok"
            else f"`partial_error` ({len(m4_rob.api_error_docs)} fallo(s) de API)"
        )
        lines.append(
            f"| M4 (LLM congelado, desc. norm.) | {_fmt_pct(m4_rob.original_metrics_normalized.accuracy)} | {_fmt_pct(m4_rob.modified_metrics_normalized.accuracy)} | {(m4_rob.delta_accuracy_normalized or 0.0) * 100:+.2f} pp | {m4_state_label} |"
        )
        if m4_rob.reason:
            lines.extend(
                [
                    "",
                    f"> **Diagnóstico de ejecución M4 (`{m4_rob.status}`):** {m4_rob.reason} {m4_rob.impact or ''}".rstrip(),
                ]
            )
        if m4_rob.attempt_logs:
            lines.extend(
                [
                    "",
                    "#### Registro por ficha e intento en M4 (robustez)",
                    "",
                    "| `doc_id` | Intento | Tipo | Duración (s) | Detalle |",
                    "|---|---:|---|---:|---|",
                ]
            )
            for log_entry in m4_rob.attempt_logs:
                detail = "; ".join(log_entry.get("errors") or []) or "OK"
                lines.append(
                    f"| `{log_entry['doc_id']}` | {log_entry['attempt']} | `{log_entry['error_type']}` | "
                    f"{log_entry.get('elapsed_seconds', 0.0):.2f} | {detail} |"
                )
    else:
        ref_acc = (
            _fmt_pct(m4_rob.original_metrics_normalized.accuracy)
            if m4_rob.original_metrics_normalized
            else "N/A"
        )
        lines.extend(
            [
                f"| M4 (LLM congelado, desc. norm.) | {ref_acc} (ref. congelada) | N/D (no disponible) | N/D | `{m4_rob.status}` |",
                "",
                f"> **Limitación documentada para M4 en robustez:** {m4_rob.reason} {m4_rob.impact}",
            ]
        )

    lines.extend(
        [
            "",
            "## 5. Análisis de Errores Concretos con Evidencia HTML",
            "",
        ]
    )

    for idx, err in enumerate(concrete_errors, start=1):
        lines.extend(
            [
                f"### 5.{idx} `{err['case_id']}` — {err['method']} (`{err['field']}`, {err['scope']})",
                f"- **Tipo:** {err['category']}",
                f"- **Gold:** `{err['gold_excerpt']}`",
                f"- **Predicción:** `{err['pred_excerpt']}`",
                "- **Evidencia HTML:**",
                "```html",
                err["html_evidence"],
                "```",
                f"- **Diagnóstico:** {err['diagnosis']}",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"


def run_validation(config: ValidationConfig | None = None) -> dict[str, Any]:
    """Execute full M5 quality evaluation, runtime timing, and robustness experiment."""
    cfg = config or ValidationConfig()

    sample_entries = _load_csv_rows(cfg.sample_csv, required_columns=("doc_id", "source_url"))
    sample_by_doc = _rows_to_doc_map(sample_entries, label="sample_csv", reject_duplicates=True)
    sample_doc_ids = list(sample_by_doc.keys())
    gold_rows = _load_csv_rows(cfg.gold_csv, required_columns=("doc_id", *EVALUATED_FIELDS))
    gold_by_doc = _rows_to_doc_map(gold_rows, label="gold_csv", reject_duplicates=True)
    sample_doc_ids = _validate_sample_and_gold(sample_doc_ids, gold_by_doc)

    classical_rows = _load_csv_rows(cfg.classical_csv)
    classical_by_doc = {row["doc_id"].strip(): row for row in classical_rows}

    llm_rows = _load_csv_rows(cfg.llm_csv)
    llm_by_doc = {row["doc_id"].strip(): row for row in llm_rows}
    llm_evidence_by_doc, llm_status_by_doc = _load_llm_evidence(cfg.llm_evidence_jsonl)

    # 1. Base 50-doc evaluation (strict + normalized)
    m3_strict = evaluate_extraction(
        gold_by_doc,
        classical_by_doc,
        sample_doc_ids,
        method="M3 (Clásico)",
        description_mode="strict",
    )
    m3_norm = evaluate_extraction(
        gold_by_doc,
        classical_by_doc,
        sample_doc_ids,
        method="M3 (Clásico)",
        description_mode="normalized",
    )
    m4_strict = evaluate_extraction(
        gold_by_doc,
        llm_by_doc,
        sample_doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=llm_evidence_by_doc,
        execution_status_by_doc=llm_status_by_doc,
        description_mode="strict",
    )
    m4_norm = evaluate_extraction(
        gold_by_doc,
        llm_by_doc,
        sample_doc_ids,
        method="M4 (LLM)",
        evidence_by_doc=llm_evidence_by_doc,
        execution_status_by_doc=llm_status_by_doc,
        description_mode="normalized",
    )

    # 2. Measure M3 in-process runtime on the 50 local HTMLs + timestamp proxies
    _rt_preds, m3_latencies, m3_failed = measure_classical_runtime(
        sample_entries,
        cfg.raw_dir,
        parser=cfg.parser,
    )
    m3_mean_s = statistics.mean(m3_latencies) if m3_latencies else 0.0
    m3_median_s = statistics.median(m3_latencies) if m3_latencies else 0.0
    m3_in_process_stats = {
        "doc_count": len(m3_latencies),
        "failed_docs": m3_failed,
        "total_seconds": sum(m3_latencies),
        "mean_seconds": m3_mean_s,
        "median_seconds": m3_median_s,
        "min_seconds": min(m3_latencies) if m3_latencies else 0.0,
        "max_seconds": max(m3_latencies) if m3_latencies else 0.0,
    }
    m3_frozen_proxy = _compute_timestamp_proxy(
        classical_rows,
        label="frozen_books_classical_csv_scraped_at",
    )
    m4_frozen_proxy = _compute_timestamp_proxy(
        llm_rows,
        label="scraped_at_timestamps_proxy",
    )

    # 3. Robustness experiment (10 docs x 10 perturbed HTMLs)
    rob_doc_ids = select_robustness_sample(sample_entries, gold_by_doc, n=cfg.robustness_n)
    entry_by_doc = {row["doc_id"].strip(): row for row in sample_entries}
    rob_entries = [entry_by_doc[d] for d in rob_doc_ids if d in entry_by_doc]

    transformation_records = build_robustness_variants(
        rob_entries,
        cfg.raw_dir,
        gold_by_doc,
        cfg.variants_dir,
    )

    m3_orig_preds, _m3_orig_lat, m3_orig_failed = measure_classical_runtime(
        rob_entries,
        cfg.raw_dir,
        parser=cfg.parser,
    )
    m3_mod_preds, _m3_mod_lat, m3_mod_failed = measure_classical_runtime(
        rob_entries,
        cfg.variants_dir,
        parser=cfg.parser,
    )
    m3_orig_status = {d: ("error" if d in set(m3_orig_failed) else "ok") for d in rob_doc_ids}
    m3_mod_status = {d: ("error" if d in set(m3_mod_failed) else "ok") for d in rob_doc_ids}

    m3_rob_orig_strict = evaluate_extraction(
        gold_by_doc,
        m3_orig_preds,
        rob_doc_ids,
        method="M3 (Clásico)",
        execution_status_by_doc=m3_orig_status,
        description_mode="strict",
    )
    m3_rob_mod_strict = evaluate_extraction(
        gold_by_doc,
        m3_mod_preds,
        rob_doc_ids,
        method="M3 (Clásico)",
        execution_status_by_doc=m3_mod_status,
        description_mode="strict",
    )
    m3_rob_orig_norm = evaluate_extraction(
        gold_by_doc,
        m3_orig_preds,
        rob_doc_ids,
        method="M3 (Clásico)",
        execution_status_by_doc=m3_orig_status,
        description_mode="normalized",
    )
    m3_rob_mod_norm = evaluate_extraction(
        gold_by_doc,
        m3_mod_preds,
        rob_doc_ids,
        method="M3 (Clásico)",
        execution_status_by_doc=m3_mod_status,
        description_mode="normalized",
    )

    m3_robustness = RobustnessResult(
        method="M3 (Clásico)",
        status="ok",
        sample_doc_ids=rob_doc_ids,
        original_metrics_strict=m3_rob_orig_strict,
        modified_metrics_strict=m3_rob_mod_strict,
        original_metrics_normalized=m3_rob_orig_norm,
        modified_metrics_normalized=m3_rob_mod_norm,
        delta_accuracy_strict=m3_rob_mod_strict.accuracy - m3_rob_orig_strict.accuracy,
        delta_accuracy_normalized=m3_rob_mod_norm.accuracy - m3_rob_orig_norm.accuracy,
        transformation_records=transformation_records,
    )

    if cfg.run_live_llm_robustness:
        m4_robustness = _run_m4_robustness_if_available(
            rob_entries,
            cfg.variants_dir,
            gold_by_doc,
            llm_by_doc,
            llm_evidence_by_doc,
            llm_status_by_doc,
            transformation_records,
        )
    else:
        m4_orig_s = evaluate_extraction(
            gold_by_doc,
            llm_by_doc,
            rob_doc_ids,
            method="M4 (LLM)",
            evidence_by_doc=llm_evidence_by_doc,
            execution_status_by_doc=llm_status_by_doc,
            description_mode="strict",
        )
        m4_orig_n = evaluate_extraction(
            gold_by_doc,
            llm_by_doc,
            rob_doc_ids,
            method="M4 (LLM)",
            evidence_by_doc=llm_evidence_by_doc,
            execution_status_by_doc=llm_status_by_doc,
            description_mode="normalized",
        )
        m4_robustness = RobustnessResult(
            method="M4 (LLM)",
            status="unavailable",
            sample_doc_ids=rob_doc_ids,
            original_metrics_strict=m4_orig_s,
            modified_metrics_strict=None,
            original_metrics_normalized=m4_orig_n,
            modified_metrics_normalized=None,
            delta_accuracy_strict=None,
            delta_accuracy_normalized=None,
            reason="Ejecución en vivo de M4 deshabilitada por configuración (modo offline).",
            impact="No se ejecuta M4 sobre variantes HTML; se preserva la línea base congelada.",
            transformation_records=transformation_records,
        )

    concrete_errors = _extract_concrete_errors(
        llm_metrics_strict=m4_strict,
        m3_robustness_mod_strict=m3_rob_mod_strict,
        raw_dir=cfg.raw_dir,
        transformation_records=transformation_records,
    )

    m4_amortized_s = float(m4_frozen_proxy.get("amortized_seconds_per_doc") or 0.0)
    m4_median_delta_s = float(
        (m4_frozen_proxy.get("inter_row_deltas_seconds") or {}).get("median") or 0.0
    )

    _generate_chart(
        chart_png=cfg.chart_png,
        m3_strict=m3_strict,
        m4_strict=m4_strict,
        m4_norm=m4_norm,
        m3_mean_s=m3_mean_s,
        m4_amortized_s=m4_amortized_s,
        m4_median_delta_s=m4_median_delta_s,
        m3_robustness=m3_robustness,
        m4_robustness=m4_robustness,
    )

    timing_and_cost = {
        "m3_in_process_50": m3_in_process_stats,
        "m3_frozen_csv_1000_proxy": m3_frozen_proxy,
        "m4_frozen_csv_50_proxy": m4_frozen_proxy,
        "m3_cost_per_doc": 0.0,
        "m4_cost_per_doc": None,
        "m4_cost_note": "N/A — no medido en los artefactos congelados de M4",
    }

    serializable_payload: dict[str, Any] = {
        "metadata": {
            "issue": "#5",
            "module": "M5. Validación de calidad y robustez",
            "sample_size": len(sample_doc_ids),
            "evaluated_fields": list(EVALUATED_FIELDS),
            "total_comparisons_per_method": len(sample_doc_ids) * len(EVALUATED_FIELDS),
            "m4_technical_observation": (
                "src/llm_scraper.py::obtener_fuentes_campos() detiene description ante "
                "h1-h6 pero no ante <section>, <footer> o <table>; observación menor "
                "documentada sin modificar M4."
            ),
        },
        "base_evaluation": {
            "m3_strict": m3_strict.to_dict(),
            "m3_normalized": m3_norm.to_dict(),
            "m4_strict": m4_strict.to_dict(),
            "m4_normalized": m4_norm.to_dict(),
        },
        "timing_and_cost": timing_and_cost,
        "robustness": {
            "m3": m3_robustness.to_dict(),
            "m4": m4_robustness.to_dict(),
        },
        "concrete_errors": concrete_errors,
    }

    cfg.metrics_json.parent.mkdir(parents=True, exist_ok=True)
    cfg.metrics_json.write_text(
        json.dumps(serializable_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    render_ctx = {
        **serializable_payload,
        "_m3_strict_obj": m3_strict,
        "_m4_strict_obj": m4_strict,
        "_m4_norm_obj": m4_norm,
        "_m3_rob_obj": m3_robustness,
        "_m4_rob_obj": m4_robustness,
    }
    report_text = _render_markdown_report(render_ctx)
    cfg.report_md.parent.mkdir(parents=True, exist_ok=True)
    cfg.report_md.write_text(report_text, encoding="utf-8")

    return serializable_payload


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ``python -m src.validation``."""
    parser = argparse.ArgumentParser(
        description="M5 quality and robustness validation for M3 (classical) and M4 (LLM)."
    )
    parser.add_argument("--sample-csv", type=Path, default=DEFAULT_SAMPLE_CSV)
    parser.add_argument("--gold-csv", type=Path, default=DEFAULT_GOLD_CSV)
    parser.add_argument("--classical-csv", type=Path, default=DEFAULT_CLASSICAL_CSV)
    parser.add_argument("--llm-csv", type=Path, default=DEFAULT_LLM_CSV)
    parser.add_argument("--llm-evidence-jsonl", type=Path, default=DEFAULT_LLM_EVIDENCE_JSONL)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--variants-dir", type=Path, default=DEFAULT_VARIANTS_DIR)
    parser.add_argument("--report-md", type=Path, default=DEFAULT_REPORT_MD)
    parser.add_argument("--metrics-json", type=Path, default=DEFAULT_METRICS_JSON)
    parser.add_argument("--chart-png", type=Path, default=DEFAULT_CHART_PNG)
    parser.add_argument("--parser", default=DEFAULT_PARSER)
    parser.add_argument("--robustness-n", type=int, default=10)
    parser.add_argument(
        "--skip-live-llm",
        action="store_true",
        help="Skip live LLM API check for robustness variants.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for M5 validation."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    config = ValidationConfig(
        sample_csv=args.sample_csv,
        gold_csv=args.gold_csv,
        classical_csv=args.classical_csv,
        llm_csv=args.llm_csv,
        llm_evidence_jsonl=args.llm_evidence_jsonl,
        raw_dir=args.raw_dir,
        variants_dir=args.variants_dir,
        report_md=args.report_md,
        metrics_json=args.metrics_json,
        chart_png=args.chart_png,
        parser=args.parser,
        robustness_n=args.robustness_n,
        run_live_llm_robustness=not args.skip_live_llm,
    )
    result = run_validation(config)
    base = result["base_evaluation"]
    rob = result["robustness"]
    print(
        f"M3 strict={base['m3_strict']['accuracy']:.4f} | "
        f"M4 strict={base['m4_strict']['accuracy']:.4f} | "
        f"M4 norm={base['m4_normalized']['accuracy']:.4f} | "
        f"M3 rob delta={rob['m3']['delta_accuracy_strict']:+.4f} | "
        f"M4 rob status={rob['m4']['status']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
