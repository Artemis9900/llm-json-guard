"""Pure-function JSON repair and validation for model-generated text.

Supported repair steps (applied only when they change the text):

* extract the first fenced code block or scan past surrounding prose;
* remove ``//`` and ``/* ... */`` comments outside strings;
* convert Python ``True``/``False``/``None`` literals outside strings;
* extract the first balanced object/array and discard trailing prose;
* remove trailing commas before ``}`` / ``]``;
* fix mismatched closing brackets, close an unterminated string and append
  missing closing brackets.

This is deliberately not a general JavaScript parser and it does not evaluate
input.  Single-quoted strings and arbitrary syntax errors remain invalid.
"""
from __future__ import annotations

import json
import re


def strip_code_fence(text: str) -> str:
    """Remove Markdown code fences around a JSON payload."""
    trimmed = text.strip()
    fenced = re.search(r"```[A-Za-z0-9_-]*\s*\n?(.*?)```", trimmed, re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    if trimmed.startswith("```"):
        trimmed = re.sub(r"^```[A-Za-z0-9_-]*\s*\n?", "", trimmed)
        trimmed = re.sub(r"\n?```\s*$", "", trimmed)
    return trimmed.strip()


def _strip_json_comments(text: str) -> str:
    """Remove // and /* */ comments while preserving string contents."""
    result: list[str] = []
    index = 0
    in_string = False
    escaped = False
    length = len(text)
    while index < length:
        char = text[index]
        if in_string:
            result.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            result.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            index += 2
            while index < length and text[index] not in "\r\n":
                index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                if text[index] in "\r\n":
                    result.append(text[index])
                index += 1
            if index + 1 < length:
                index += 2
            else:
                index = length
            continue
        result.append(char)
        index += 1
    return "".join(result)


def _replace_python_literals(text: str) -> str:
    mapping = {"True": "true", "False": "false", "None": "null"}
    result: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(text):
        char = text[index]
        if in_string:
            result.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            result.append(char)
            index += 1
            continue
        if char.isalpha() or char == "_":
            end = index + 1
            while end < len(text) and (text[end].isalnum() or text[end] == "_"):
                end += 1
            word = text[index:end]
            result.append(mapping.get(word, word))
            index = end
            continue
        result.append(char)
        index += 1
    return "".join(result)


def extract_json_candidate(text: str) -> str:
    """Return the first object/array, dropping prose before and after it."""
    cleaned = strip_code_fence(text)
    stripped = cleaned.lstrip()
    if not stripped:
        return ""
    if stripped[0] in "{[":
        start = len(cleaned) - len(stripped)
    else:
        match = re.search(
            r'[\[{](?=\s*(?:[\[{\"\]}\-0-9]|true\b|false\b|null\b))',
            cleaned,
        )
        if match:
            start = match.start()
        else:
            starts = [position for position in (cleaned.find("{"), cleaned.find("[")) if position >= 0]
            if not starts:
                return cleaned.strip()
            start = min(starts)
    stack: list[str] = []
    in_string = False
    escaped = False
    for index in range(start, len(cleaned)):
        char = cleaned[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            stack.append(char)
        elif char in "}]":
            if stack:
                stack.pop()
            if not stack:
                return cleaned[start : index + 1].strip()
    return cleaned[start:].strip()


def _repair_structure(text: str) -> str:
    output: list[str] = []
    stack: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            output.append(char)
            continue
        if char in "{[":
            stack.append(char)
            output.append(char)
            continue
        if char in "}]":
            if stack:
                opener = stack.pop()
                expected = "}" if opener == "{" else "]"
                output.append(expected)
            # stray closing brackets are dropped
            continue
        output.append(char)

    if in_string:
        if escaped:
            output.append("\\")
        output.append('"')
    for opener in reversed(stack):
        output.append("}" if opener == "{" else "]")
    return "".join(output)


def repair_json_with_trace(text: str) -> tuple[str, list[str]]:
    """Repair JSON and report which transformations changed the input."""
    changes: list[str] = []
    current = text
    for name, transform in (
        ("code-fence", strip_code_fence),
        ("extract-json", extract_json_candidate),
        ("comments", _strip_json_comments),
        ("python-literals", _replace_python_literals),
        ("trailing-commas", lambda value: re.sub(r",(\s*[}\]])", r"\1", value)),
        ("trailing-comma-at-eof", lambda value: re.sub(r",\s*$", "", value)),
        ("structure", _repair_structure),
    ):
        updated = transform(current)
        if updated != current:
            changes.append(name)
        current = updated
    return current.strip(), changes


def repair_json(text: str) -> str:
    """Best-effort repair; use :func:`repair_and_validate` to confirm validity."""
    return repair_json_with_trace(text)[0]


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")


def validate_json(text: str, required: list[str] | None = None) -> tuple[bool, list[str]]:
    """Parse strict JSON and check required top-level object keys."""
    errors: list[str] = []
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        return False, [f"JSON 解析失败: {exc.msg} (line {exc.lineno})"]
    except ValueError as exc:
        return False, [f"JSON 解析失败: {exc}"]
    if required:
        if not isinstance(data, dict):
            errors.append("顶层不是对象，无法检查必需字段")
        else:
            for key in required:
                if key not in data:
                    errors.append(f"缺少必需字段: {key}")
    return len(errors) == 0, errors


def repair_and_validate(text: str, required: list[str] | None = None) -> dict:
    """Repair then validate; expose parsed data only when validation passes."""
    repaired, changes = repair_json_with_trace(text)
    ok, errors = validate_json(repaired, required)
    data = json.loads(repaired, parse_constant=_reject_constant) if ok else None
    return {
        "ok": ok,
        "repaired": repaired,
        "errors": errors,
        "data": data,
        "changes": changes,
    }
