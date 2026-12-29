import csv
import hashlib
from unittest.mock import Mock

import pytest
import requests

from src.downloader import Config, FIELDS, main, run

URL = "https://books.toscrape.com/catalogue/book_1/index.html"


def prepare(tmp_path, rows=None):
    manifest = tmp_path / "urls.csv"
    with manifest.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["doc_id", "source_url", "catalogue_url", "discovered_at"])
        w.writerows(rows if rows is not None else [["abc", URL, "https://books.toscrape.com/", "2026-12-28T18:35:00+00:00"]])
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


def test_redirect_blank_location_rejected_before_next_request(tmp_path):
    config = prepare(tmp_path)
    result, session = execute(config, [response(302, headers={"Location": "   "})])
    assert result["failed"] == 1
    assert session.get.call_count == 1
    assert not (config.raw_dir / "abc.html").exists()


@pytest.mark.parametrize("body", [b"", b" \r\n\t"])
def test_empty_or_whitespace_html_rejected(tmp_path, body):
    config = prepare(tmp_path)
    result, _ = execute(config, [response(content=body)])
    assert result["failed"] == 1
    assert rows(config)[-1]["status"] == "failed"
    assert not (config.raw_dir / "abc.html").exists()


def run_with_waits(config, outcomes):
    session = Mock()
    session.headers = {}
    session.get.side_effect = outcomes
    now, waits = [0.0], []
    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds
    result = run(config, session=session, sleep=sleep, clock=lambda: now[0])
    return result, session, waits


@pytest.mark.parametrize("status", [429, 503])
def test_retry_after_waits_exact_seconds(tmp_path, status):
    config = prepare(tmp_path)
    result, session, waits = run_with_waits(
        config, [response(status, headers={"Retry-After": "7"}), response()])
    assert result["downloaded"] == 1
    assert session.get.call_count == 2
    assert [w for w in waits if w > 0] == [7]


@pytest.mark.parametrize("status", [500, 502, 504])
def test_exponential_backoff_1_2_4(tmp_path, status):
    config = prepare(tmp_path)
    result, session, waits = run_with_waits(
        config, [response(status), response(status), response(status), response()])
    assert result["downloaded"] == 1
    assert session.get.call_count == 4
    assert [w for w in waits if w > 0] == [1, 2, 4]


def test_503_backoff_stops_at_limit_before_third_retry(tmp_path):
    config = prepare(tmp_path)
    result, session, waits = run_with_waits(config, [response(503)] * 3)
    assert result["stopped"]
    assert session.get.call_count == 3
    assert [w for w in waits if w > 0] == [1, 2]


def test_changed_hash_triggers_redownload(tmp_path):
    config = prepare(tmp_path)
    execute(config, [response(content=b"original")])
    (config.raw_dir / "abc.html").write_bytes(b"modificado")
    result, session = execute(config, [response(content=b"nueva")])
    assert result["downloaded"] == 1
    assert session.get.call_count == 1
    assert (config.raw_dir / "abc.html").read_bytes() == b"nueva"


def test_empty_manifest_has_no_coverage(tmp_path):
    config = prepare(tmp_path, [])
    result, session = execute(config, [])
    assert result["unique_urls"] == 0
    assert result["coverage"] is None
    assert not config.log.exists()
    session.get.assert_not_called()


def test_update_failure_preserves_existing_file(tmp_path):
    config = prepare(tmp_path)
    execute(config, [response(content=b"original")])
    config.update = True
    result, session = execute(config, [response(404)])
    assert result["failed"] == 1
    assert session.get.call_count == 1
    assert (config.raw_dir / "abc.html").read_bytes() == b"original"
    assert rows(config)[-1]["status"] == "failed"


def test_original_utf8_bytes_preserved(tmp_path):
    config = prepare(tmp_path)
    raw = "<html>Precio £51.77</html>".encode("utf-8")
    execute(config, [response(content=raw)])
    assert (config.raw_dir / "abc.html").read_bytes() == raw
    assert rows(config)[-1]["sha256"] == hashlib.sha256(raw).hexdigest()


def test_relative_redirect_is_followed(tmp_path):
    config = prepare(tmp_path)
    result, session = execute(config, [response(302, headers={"Location": "../other_2/index.html"}), response()])
    assert result["downloaded"] == 1
    assert session.get.call_args_list[1].args[0] == "https://books.toscrape.com/catalogue/other_2/index.html"
    assert rows(config)[-1]["final_url"] == "https://books.toscrape.com/catalogue/other_2/index.html"


def test_sixth_redirect_is_rejected(tmp_path):
    config = prepare(tmp_path)
    result, session = execute(config, [response(302, headers={"Location": f"/catalogue/{n}/index.html"}) for n in range(6)])
    assert result["failed"] == 1
    assert session.get.call_count == 6
    assert not (config.raw_dir / "abc.html").exists()


def test_duplicate_and_invalid_rows(tmp_path):
    valid = ["abc", URL, "", ""]
    config = prepare(tmp_path, [valid, valid, ["", URL, "", ""]])
    result, session = execute(config, [response()])
    assert result["duplicates"] == 1
    assert result["invalid"] == 1
    assert result["unique_urls"] == 1
    assert result["coverage"] == 1
    assert session.get.call_count == 1
    assert [r["status"] for r in rows(config)] == ["failed", "downloaded"]


def test_main_empty_manifest(tmp_path, capsys):
    config = prepare(tmp_path, [])
    assert main(["--manifest", str(config.manifest), "--raw-dir", str(config.raw_dir),
                 "--log", str(config.log)]) == 0
    assert '"coverage": null' in capsys.readouterr().out


def test_main_invalid_row_returns_one(tmp_path):
    config = prepare(tmp_path, [["", URL, "", ""]])
    assert main(["--manifest", str(config.manifest), "--raw-dir", str(config.raw_dir),
                 "--log", str(config.log)]) == 1


def test_missing_columns_are_named(tmp_path, capsys):
    path = tmp_path / "invalid.csv"
    path.write_text("doc_id,source_url\n", encoding="utf-8")
    assert main(["--manifest", str(path)]) == 1
    output = capsys.readouterr().out
    assert "catalogue_url" in output and "discovered_at" in output
