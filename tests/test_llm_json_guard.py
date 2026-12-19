from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner

from llm_json_guard import repair_and_validate, repair_json, validate_json
from llm_json_guard.cli import main
from llm_json_guard.core import (
    extract_json_candidate,
    repair_json_with_trace,
    strip_code_fence,
)

ROOT = Path(__file__).resolve().parents[1]


def test_strip_code_fence_json_and_prose():
    assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    text = 'Here is the result:\n```JSON\n{"a": 1}\n```\nDone.'
    assert strip_code_fence(text) == '{"a": 1}'


def test_repair_balanced_trailing_commas():
    repaired = repair_json('{"name": "demo", "tags": ["x",],}')
    assert json.loads(repaired) == {"name": "demo", "tags": ["x"]}


def test_repair_unbalanced_object_and_array():
    repaired = repair_json('{"name": "demo", "items": [1, 2')
    assert json.loads(repaired) == {"name": "demo", "items": [1, 2]}


def test_repair_unclosed_string():
    repaired = repair_json('{"name": "demo')
    assert json.loads(repaired) == {"name": "demo"}


def test_repair_trailing_backslash_in_string():
    repaired = repair_json('{"path": "C:\\\\temp\\\\')
    assert json.loads(repaired) == {"path": "C:\\temp\\"}


def test_repair_single_trailing_backslash_in_unclosed_string():
    malformed = '{"path": "C:\\\\temp' + "\\"
    repaired = repair_json(malformed)
    assert json.loads(repaired) == {"path": "C:\\temp\\"}


def test_repair_mismatched_closer():
    repaired = repair_json('{"outer": {"inner": [1, 2]}}')
    assert json.loads(repaired) == {"outer": {"inner": [1, 2]}}
    repaired = repair_json('{"outer": {"inner": 1]')
    assert json.loads(repaired) == {"outer": {"inner": 1}}


def test_repair_comments_and_python_literals():
    malformed = """{
      // model comment
      "ok": True,
      /* block comment */
      "missing": None,
      "flag": False,
    }"""
    repaired = repair_json(malformed)
    assert json.loads(repaired) == {"ok": True, "missing": None, "flag": False}


def test_strings_are_not_treated_as_comments_or_literals():
    source = '{"url": "https://example.com/a//b", "text": "True None // keep"}'
    repaired = repair_json(source)
    assert json.loads(repaired) == json.loads(source)


def test_extract_json_from_surrounding_prose():
    text = 'Sure! Here is the payload: {"title": "x", "items": [1, 2]} Hope this helps.'
    assert extract_json_candidate(text) == '{"title": "x", "items": [1, 2]}'


def test_extract_json_skips_bracket_in_prose():
    text = 'Result [draft]: {"title": "final"}'
    assert extract_json_candidate(text) == '{"title": "final"}'


def test_extract_json_array_from_code_fence():
    text = '```json\n[{"id": 1}, {"id": 2}]\n```'
    repaired = repair_json(text)
    assert json.loads(repaired) == [{"id": 1}, {"id": 2}]


def test_trace_lists_changes():
    repaired, changes = repair_json_with_trace('```json\n{"a": True,}\n```')
    assert json.loads(repaired) == {"a": True}
    assert "code-fence" in changes
    assert "python-literals" in changes
    assert "trailing-commas" in changes or "trailing-comma-at-eof" in changes


def test_validate_required_keys():
    ok, errors = validate_json('{"title": "x"}', ["title", "body"])
    assert not ok
    assert any("body" in error for error in errors)
    ok, errors = validate_json('{"title": "x", "body": "y"}', ["title", "body"])
    assert ok and errors == []


def test_validate_requires_object_for_required_keys():
    ok, errors = validate_json("[1, 2]", ["title"])
    assert not ok
    assert "顶层不是对象" in errors[0]


def test_validate_rejects_nonstandard_nan():
    ok, errors = validate_json('{"value": NaN}')
    assert not ok
    assert "non-standard" in errors[0]


def test_repair_and_validate_roundtrip():
    summary = repair_and_validate('```\n{"title": "x", "body": "y",}\n```', ["title", "body"])
    assert summary["ok"]
    assert summary["data"] == {"title": "x", "body": "y"}
    assert summary["errors"] == []
    assert summary["changes"]


def test_repair_and_validate_irreparable():
    summary = repair_and_validate("not json at all", ["title"])
    assert summary["ok"] is False
    assert summary["data"] is None
    assert summary["errors"]


def test_repair_and_validate_llm_payload():
    payload = '''Here is JSON:
```json
{
  // generated
  "title": "报告",
  "published": True,
  "summary": "片段",
  "tags": ["a", "b",],
}
```
Thanks!'''
    summary = repair_and_validate(payload, ["title", "summary"])
    assert summary["ok"]
    assert summary["data"]["published"] is True
    assert summary["data"]["tags"] == ["a", "b"]


def test_cli_repair_to_file(tmp_path: Path):
    source = tmp_path / "broken.txt"
    source.write_text('```json\n{"title": "x", "ok": True,}\n```', encoding="utf-8")
    target = tmp_path / "nested" / "fixed.json"
    result = CliRunner().invoke(main, ["repair", "--file", str(source), "--output", str(target)])
    assert result.exit_code == 0, result.output
    assert json.loads(target.read_text(encoding="utf-8")) == {"title": "x", "ok": True}


def test_cli_repair_to_stdout(tmp_path: Path):
    source = tmp_path / "broken.json"
    source.write_text('{"title": "x",', encoding="utf-8")
    result = CliRunner().invoke(main, ["repair", "--file", str(source)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"title": "x"}


def test_cli_repair_irreparable_exits_nonzero(tmp_path: Path):
    source = tmp_path / "bad.json"
    source.write_text("no json here", encoding="utf-8")
    result = CliRunner().invoke(main, ["repair", "--file", str(source), "--output", str(tmp_path / "out.json")])
    assert result.exit_code != 0
    assert not (tmp_path / "out.json").exists()


def test_cli_validate_good_and_bad(tmp_path: Path):
    good = tmp_path / "good.json"
    good.write_text('{"title": "x", "body": "y",}', encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["validate", "--file", str(good), "--required", "title,body"])
    assert result.exit_code == 0, result.output
    assert "校验通过" in result.output

    bad = tmp_path / "bad.json"
    bad.write_text('{"title": "x"}', encoding="utf-8")
    result = runner.invoke(main, ["validate", "--file", str(bad), "--required", "body"])
    assert result.exit_code == 1
    assert "缺少必需字段" in result.output


def test_cli_check_json_and_failure(tmp_path: Path):
    source = tmp_path / "bad.json"
    source.write_text('{"title": "x",}', encoding="utf-8")
    result = CliRunner().invoke(main, ["check", "--file", str(source), "--required", "title"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["data"] == {"title": "x"}

    result = CliRunner().invoke(main, ["check", "--file", str(source), "--required", "body"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False


def test_cli_missing_file_reports_clean_error(tmp_path: Path):
    result = CliRunner().invoke(main, ["repair", "--file", str(tmp_path / "missing.json")])
    assert result.exit_code != 0
    assert "cannot read" in result.output


def test_cli_stdin_repair():
    result = CliRunner().invoke(main, ["repair", "--file", "-"], input='{"a": 1,}')
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"a": 1}


def test_help_and_module_entry():
    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "JSON" in result.output
    run = subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", "llm_json_guard", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert "repair" in run.stdout
