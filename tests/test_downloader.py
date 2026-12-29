import csv
import hashlib
from unittest.mock import Mock

import pytest
import requests

from src.downloader import Config, FIELDS, run

URL = "https://books.toscrape.com/catalogue/book_1/index.html"


def prepare(tmp_path, rows=None):
    manifest = tmp_path / "urls.csv"
    with manifest.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["doc_id", "source_url", "catalogue_url", "discovered_at"])
        w.writerows(rows if rows is not None else [["abc", URL, "https://books.toscrape.com/", "2026"]])
    return Config(manifest=manifest, raw_dir=tmp_path / "books", log=tmp_path / "log.csv")


def response(code=200, content=b"<html>ok</html>", kind="text/html", headers=None):
    r = requests.Response()
    r.status_code = code
    r._content = content
    r.headers["Content-Type"] = kind
    r.headers.update(headers or {})
    return r


def execute(config, outcomes):
    session = Mock()
    session.headers = {}
    session.get.side_effect = outcomes
    now = [0]
    def sleep(seconds):
        now[0] += seconds
    result = run(config, session=session, sleep=sleep, clock=lambda: now[0])
    return result, session


def rows(config):
    with config.log.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == FIELDS
        return list(reader)


def test_success_and_resume(tmp_path):
    config = prepare(tmp_path)
    content = b"<html>original</html>"
    result, session = execute(config, [response(content=content)])
    assert result["coverage"] == 1
    assert (config.raw_dir / "abc.html").read_bytes() == content
    assert rows(config)[0]["sha256"] == hashlib.sha256(content).hexdigest()
    result, session = execute(config, [])
    assert result["reused"] == 1
    session.get.assert_not_called()
    assert rows(config)[-1]["status"] == "reused"


@pytest.mark.parametrize("outcome", [response(404), response(kind="application/json")])
def test_bad_response_is_logged_not_saved(tmp_path, outcome):
    config = prepare(tmp_path)
    result, session = execute(config, [outcome])
    assert result["failed"] == 1
    assert not (config.raw_dir / "abc.html").exists()
    assert rows(config)[0]["status"] == "failed"
    assert session.get.call_count == 1


def test_timeout_retries_then_success(tmp_path):
    config = prepare(tmp_path)
    result, session = execute(config, [requests.Timeout(), response()])
    assert result["downloaded"] == 1
    assert session.get.call_count == 2


def test_429_stops_after_three(tmp_path):
    config = prepare(tmp_path, [["abc", URL, "", ""], ["def", URL.replace("book_1", "other_2"), "", ""]])
    result, session = execute(config, [response(429, headers={"Retry-After": "2"})] * 3)
    assert result["stopped"] and result["pending"] == 1
    assert session.get.call_count == 3


def test_redirect_external_rejected(tmp_path):
    config = prepare(tmp_path)
    result, session = execute(config, [response(302, headers={"Location": "https://example.com/"})])
    assert result["failed"] == 1
    assert session.get.call_count == 1


def test_conflicting_manifest_rejected_before_network(tmp_path):
    config = prepare(tmp_path, [["abc", URL, "", ""], ["abc", URL + "?x=1", "", ""]])
    with pytest.raises(ValueError, match="conflicto"):
        execute(config, [])


def test_write_failure(tmp_path, monkeypatch):
    config = prepare(tmp_path)
    def fail(*args):
        raise OSError("sin espacio")
    monkeypatch.setattr("src.downloader.save_atomic", fail)
    result, _ = execute(config, [response()])
    assert result["failed"] == 1
    assert "sin espacio" in rows(config)[0]["error"]
