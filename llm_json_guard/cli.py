"""Command-line interface for llm-json-guard."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from .core import repair_and_validate


def _read_input(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise click.ClickException(f"cannot read {path}: {exc}") from exc


@click.group()
def main() -> None:
    """Repair and validate malformed JSON produced by LLMs."""


@main.command("validate")
@click.option("--file", "source", required=True, help="Input JSON file, or - for stdin.")
@click.option("--required", default="", help="Comma-separated required top-level keys.")
def validate_command(source: str, required: str) -> None:
    """Repair then validate JSON; exit 1 when invalid."""
    text = _read_input(source)
    keys = [key.strip() for key in required.split(",") if key.strip()]
    summary = repair_and_validate(text, keys)
    if summary["ok"]:
        if summary["changes"]:
            click.echo(f"JSON 校验通过（已修复: {', '.join(summary['changes'])}）")
        else:
            click.echo("JSON 校验通过")
        return
    for error in summary["errors"]:
        click.echo(error)
    raise SystemExit(1)


@main.command("repair")
@click.option("--file", "source", required=True, help="Input JSON file, or - for stdin.")
@click.option(
    "--output",
    "output_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Write repaired JSON to this file instead of stdout.",
)
def repair_command(source: str, output_path: Path | None) -> None:
    """Repair malformed JSON and print or write the valid result."""
    text = _read_input(source)
    summary = repair_and_validate(text)
    if not summary["ok"]:
        for error in summary["errors"]:
            click.echo(error, err=True)
        raise SystemExit(1)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(summary["repaired"], encoding="utf-8")
        click.echo(f"已写入 {output_path}")
    else:
        click.echo(summary["repaired"])


@main.command("check")
@click.option("--file", "source", required=True, help="Input JSON file, or - for stdin.")
@click.option("--required", default="", help="Comma-separated required top-level keys.")
def check_command(source: str, required: str) -> None:
    """Repair then validate; print a JSON diagnostic summary."""
    text = _read_input(source)
    keys = [key.strip() for key in required.split(",") if key.strip()]
    summary = repair_and_validate(text, keys)
    click.echo(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
