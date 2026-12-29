"""Adquisición secuencial y reanudable de fichas HTML de Books to Scrape."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from src.crawler import parse_retry_after

HOST = "books.toscrape.com"
FIELDS = ["doc_id", "source_url", "final_url", "status", "http_status",
          "fetched_at", "elapsed_ms", "bytes", "html_path", "sha256", "error"]
REQUIRED = {"doc_id", "source_url", "catalogue_url", "discovered_at"}
TRANSIENT = {429, 500, 502, 503, 504}
REDIRECTS = {301, 302, 303, 307, 308}
SAFE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")


def allowed(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme in {"http", "https"} and parts.hostname == HOST
                and parts.username is None and parts.password is None
                and parts.port in (None, 80, 443))
    except ValueError:
        return False


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def load_manifest(path):
    valid, invalid, pairs = [], [], set()
    by_id, by_url = {}, {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = sorted(REQUIRED - set(reader.fieldnames or []))
        if missing:
            raise ValueError("Columnas requeridas ausentes: " + ", ".join(missing))
        duplicates = 0
        for line, row in enumerate(reader, 2):
            doc = (row.get("doc_id") or "").strip()
            url = (row.get("source_url") or "").strip()
            if not SAFE_ID.fullmatch(doc) or not allowed(url):
                invalid.append((doc, url, f"Fila {line}: identificador o URL inválidos"))
                continue
            if (doc in by_id and by_id[doc] != url) or (url in by_url and by_url[url] != doc):
                raise ValueError(f"Fila {line}: conflicto entre doc_id y source_url")
            by_id[doc], by_url[url] = url, doc
            if (doc, url) in pairs:
                duplicates += 1
                continue
            pairs.add((doc, url))
            valid.append((doc, url))
    return valid, invalid, duplicates


def read_history(path):
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError("Formato de crawl_log.csv incompatible")
        return list(reader)


def append_log(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if needs_header:
            writer.writeheader()
        writer.writerow(row)
        f.flush()


def save_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            name = f.name
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        checksum = digest(Path(name))
        os.replace(name, path)
        name = None
        return checksum
    finally:
        if name is not None:
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass


@dataclass
class Config:
    manifest: Path = Path("data/processed/urls.csv")
    raw_dir: Path = Path("data/raw/books")
    log: Path = Path("data/processed/crawl_log.csv")
    delay: float = 1.0
    timeout: float = 15.0
    retries: int = 3
    update: bool = False


def run(config, session=None, sleep=time.sleep, clock=time.monotonic):
    if config.delay < 1 or config.timeout <= 0 or not 0 <= config.retries <= 3:
        raise ValueError("Configuración de tiempo o reintentos inválida")
    entries, invalid, duplicates = load_manifest(config.manifest)
    history = read_history(config.log)
    owned = session is None
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", "books-scraping-ri-student-project/1.0")
    summary = dict(unique_urls=len(entries), downloaded=0, reused=0, failed=0,
                   pending=0, invalid=len(invalid), duplicates=duplicates, coverage=None,
                   stopped=False, stop_reason="")
    last_request = None
    consecutive = 0
    def empty_row(doc, url):
        return dict.fromkeys(FIELDS, "") | {"doc_id": doc, "source_url": url}
    def log(row):
        append_log(config.log, row)
        history.append(row)
    try:
        for doc, url, error in invalid:
            row = empty_row(doc, url)
            row.update(status="failed", error=error)
            log(row)
        for index, (doc, source) in enumerate(entries):
            start = clock()
            row = empty_row(doc, source)
            output = config.raw_dir / (doc + ".html")
            previous = next((r for r in reversed(history)
                             if r["doc_id"] == doc and r["source_url"] == source
                             and r["status"] in ("downloaded", "reused") and r["sha256"]), None)
            try:
                reusable = (not config.update and previous and output.is_file()
                            and digest(output) == previous["sha256"])
            except OSError:
                reusable = False
            if reusable:
                row.update(status="reused", final_url=previous["final_url"],
                           bytes=output.stat().st_size, html_path=str(output),
                           sha256=previous["sha256"], elapsed_ms=round((clock()-start)*1000))
                log(row)
                summary["reused"] += 1
                continue
            url = source
            redirects = retries = 0
            response = None
            error = ""
            while True:
                if last_request is not None:
                    sleep(max(0, config.delay - (clock() - last_request)))
                last_request = clock()
                row["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                row["final_url"] = url
                try:
                    response = session.get(url, timeout=config.timeout, allow_redirects=False)
                    code = response.status_code
                    row["http_status"] = code
                    consecutive = consecutive + 1 if code in (429, 503) else 0
                    if consecutive >= 3:
                        summary["stopped"] = True
                        summary["stop_reason"] = f"Tres respuestas consecutivas 429/503; Retry-After: {response.headers.get('Retry-After', '')}"
                        error = summary["stop_reason"]
                        break
                    if code in REDIRECTS:
                        location = response.headers.get("Location", "").strip()
                        target = urljoin(url, location)
                        redirects += 1
                        if not location or not allowed(target) or redirects > 5:
                            error = "Redirección inválida, externa o límite excedido"
                            break
                        url = target
                        continue
                    if code in TRANSIENT and retries < config.retries:
                        wait = parse_retry_after(response.headers.get("Retry-After")) if code in (429, 503) else None
                        sleep(wait if wait is not None else 2 ** retries)
                        retries += 1
                        continue
                    if code != 200:
                        error = f"HTTP {code}"
                    elif response.headers.get("Content-Type", "").split(";")[0].strip().lower() != "text/html":
                        error = "Contenido no HTML"
                    elif not response.content.strip():
                        error = "Contenido HTML vacío"
                    else:
                        checksum = save_atomic(output, response.content)
                        row.update(status="downloaded", bytes=len(response.content),
                                   html_path=str(output), sha256=checksum)
                    break
                except requests.RequestException as exc:
                    row["http_status"] = ""
                    if retries < config.retries:
                        sleep(2 ** retries)
                        retries += 1
                        continue
                    error = f"Error de conexión: {exc}"
                    break
                except OSError as exc:
                    error = f"Error de escritura: {exc}"
                    break
            if error:
                row.update(status="failed", error=error)
                summary["failed"] += 1
            else:
                summary["downloaded"] += 1
            row["elapsed_ms"] = round((clock()-start)*1000)
            log(row)
            if summary["stopped"]:
                summary["pending"] = len(entries) - index - 1
                break
        if entries:
            summary["coverage"] = (summary["downloaded"] + summary["reused"]) / len(entries)
        return summary
    finally:
        if owned:
            session.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Config.manifest)
    parser.add_argument("--raw-dir", type=Path, default=Config.raw_dir)
    parser.add_argument("--log", type=Path, default=Config.log)
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run(Config(manifest=args.manifest, raw_dir=args.raw_dir,
                            log=args.log, update=args.update))
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Error: {exc}")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["failed"] or result["invalid"] or result["stopped"]))


if __name__ == "__main__":
    raise SystemExit(main())
