"""Command-line entry point.

    c4parse <diagram> [-o out.md]                 # single diagram
    c4parse a.drawio b.vsdx c.svg -o handover.md  # combined handover doc
    c4parse spec.docx -o handover.md              # extract & convert doc images
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, convert
from .render import render, render_many

_FORMATS = ["auto", "mermaid", "drawio", "plantuml", "structurizr",
            "vsdx", "svg", "image"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="c4parse",
        description="Convert architecture diagram(s) into a security-analysis "
                    "text document (data-flow diagram + STRIDE prompt).",
        epilog="Source formats (Mermaid/draw.io/PlantUML/Structurizr/Visio) "
               "are reliable; SVG and raster images are best-effort — verify "
               "before trusting.",
    )
    p.add_argument("input", nargs="+",
                   help="diagram file(s) (.mmd/.drawio/.puml/.dsl/.vsdx/.svg/"
                        ".png/…) and/or .docx documents to extract images from")
    p.add_argument("-o", "--output", help="write markdown here (default: stdout)")
    p.add_argument("-f", "--format", choices=_FORMATS, default="auto",
                   help="force a parser for non-.docx inputs (default: auto)")
    p.add_argument("--media-dir",
                   help="where to extract .docx images (default: alongside the "
                        ".docx, in <name>_media/)")
    p.add_argument("--title", default="Architecture handover",
                   help="title for a combined handover document")
    p.add_argument("--version", action="version",
                   version=f"c4parse {__version__}")
    return p


def _expand_inputs(inputs: list[str],
                   media_dir: str | None) -> list[tuple[Path, str | None]]:
    """Resolve inputs to (path, forced_format) pairs, expanding .docx files."""
    from .extract import extract_docx_images

    resolved: list[tuple[Path, str | None]] = []
    for raw in inputs:
        path = Path(raw)
        if not path.exists():
            print(f"error: no such file: {path}", file=sys.stderr)
            continue
        if path.suffix.lower() == ".docx":
            out = Path(media_dir) if media_dir else path.with_name(
                f"{path.stem}_media")
            imgs = extract_docx_images(path, out)
            if not imgs:
                print(f"note: no raster images found in {path.name}",
                      file=sys.stderr)
            for img in imgs:
                resolved.append((img, "image"))
        else:
            resolved.append((path, None))
    return resolved


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    forced = None if args.format == "auto" else args.format

    pairs = _expand_inputs(args.input, args.media_dir)
    if not pairs:
        print("error: no usable inputs", file=sys.stderr)
        return 2

    diagrams = []
    for path, per_file_fmt in pairs:
        fmt = per_file_fmt or forced
        try:
            diagrams.append(convert(path, fmt=fmt))
        except (ValueError, RuntimeError) as exc:
            print(f"error: {path.name}: {exc}", file=sys.stderr)

    if not diagrams:
        print("error: nothing could be converted", file=sys.stderr)
        return 1

    md = render(diagrams[0]) if len(diagrams) == 1 \
        else render_many(diagrams, title=args.title)

    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        n = sum(len(d.nodes) for d in diagrams)
        e = sum(len(d.edges) for d in diagrams)
        print(f"wrote {args.output} ({len(diagrams)} diagram(s), "
              f"{n} nodes, {e} flows)", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
