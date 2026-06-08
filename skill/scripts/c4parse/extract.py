"""Extract embedded diagram images from Office documents (.docx).

A .docx is a ZIP; embedded pictures live under ``word/media/``. These are
usually **flattened snapshots** of a diagram (e.g. a Lucidchart picture pasted
into the doc), so they feed the best-effort *image* path. Whenever you can get
the original export instead (.vsdx / .drawio / .svg), do — it is far more
reliable. Pure stdlib: extraction needs nothing installed.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

# Raster formats the image path can actually read are PNG/JPG/etc.
# EMF/WMF are vector snapshots Word often stores; we extract them but flag that
# OpenCV cannot read them, so the caller can skip or convert externally.
_RASTER = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff"}
_VECTOR = {".emf", ".wmf"}


def extract_docx_images(docx: Path, out_dir: Path) -> list[Path]:
    """Extract embedded images from a .docx into ``out_dir``.

    Returns the paths of raster images (readable by the image path) in document
    order. Vector snapshots (.emf/.wmf) are skipped with a note on stderr — get
    the diagram's real export for those.
    """
    import sys

    docx, out_dir = Path(docx), Path(out_dir)
    try:
        zf = zipfile.ZipFile(docx)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Not a valid .docx (ZIP) file: {docx} ({exc})")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with zf:
        media = sorted(
            n for n in zf.namelist()
            if n.startswith("word/media/") and not n.endswith("/")
        )
        for name in media:
            suffix = Path(name).suffix.lower()
            if suffix in _VECTOR:
                print(f"note: skipping vector image {Path(name).name} "
                      "(.emf/.wmf not readable; export the diagram source "
                      "instead)", file=sys.stderr)
                continue
            if suffix not in _RASTER:
                continue
            dest = out_dir / Path(name).name
            dest.write_bytes(zf.read(name))
            written.append(dest)
    return written
