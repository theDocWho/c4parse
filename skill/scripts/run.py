#!/usr/bin/env python3
"""Self-contained entry point for the c4parse skill.

Runs c4parse using the vendored copy next to this file — no `pip install`
required. For source formats (Mermaid / draw.io / PlantUML / Structurizr) this
needs only the Python standard library, so it works in a locked-down
environment with zero package downloads.

    python3 run.py <diagram-file> [-o review.md] [-f FORMAT]

Raster images (.png/.jpg) additionally need the optional image dependencies;
see install_image_deps.sh.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from c4parse.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
