"""Command-line entry point: ``c4parse <diagram> [-o out.md]``."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, convert
from .render import render

_FORMATS = ["auto", "mermaid", "drawio", "plantuml", "structurizr", "image"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="c4parse",
        description="Convert an architecture diagram into a security-analysis "
                    "text document (data-flow diagram + STRIDE prompt).",
        epilog="Source formats (Mermaid/draw.io/PlantUML/Structurizr) are "
               "reliable; raster images are best-effort — verify before "
               "trusting.",
    )
    p.add_argument("input", help="diagram file (.mmd/.drawio/.puml/.dsl/.png/…)")
    p.add_argument("-o", "--output", help="write markdown here (default: stdout)")
    p.add_argument("-f", "--format", choices=_FORMATS, default="auto",
                   help="force a parser instead of auto-detecting")
    p.add_argument("--version", action="version",
                   version=f"c4parse {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.input)
    if not path.exists():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    try:
        diagram = convert(path, fmt=args.format)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    md = render(diagram)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        n, e = len(diagram.nodes), len(diagram.edges)
        print(f"wrote {args.output} ({n} nodes, {e} flows, "
              f"source: {diagram.provenance})", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
