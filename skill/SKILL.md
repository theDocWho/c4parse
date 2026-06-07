---
name: c4parse
description: Convert a C4 / cloud architecture diagram (Mermaid, draw.io, PlantUML, Structurizr DSL, or a PNG/JPG image) into a data-flow-diagram text document for LLM security analysis — without sending the image. Use when the user wants to security-review an architecture diagram, extract services/flows/trust-boundaries from a diagram, or turn a diagram into text for an LLM.
---

# c4parse

Turn an architecture diagram into a security-analysis text document. This skill
is **self-contained**: all the Python it needs is vendored under `scripts/`.

## When to use
- The user has an architecture/C4 diagram and wants a security (STRIDE) review.
- The user needs the diagram as **text** (e.g. their assistant blocks image uploads).
- The user wants services, flows, or trust boundaries extracted from a diagram.

## How to run (no install needed for source formats)

The runner uses the vendored package next to it — **no `pip install`**. Source
formats need only the Python standard library, so this works in a locked-down
office environment with zero package downloads:

```bash
python3 <skill-dir>/scripts/run.py <diagram-file> -o review.md
```

- **Reliable, zero-dependency source formats:**
  `.mmd .mermaid .drawio .xml .puml .plantuml .iuml .dsl`
- **Force a parser** if auto-detect fails:
  `-f {mermaid,drawio,plantuml,structurizr,image}`

## Raster images (.png/.jpg) — optional, needs setup
Image extraction is best-effort (arrow direction is guessed) and needs extra
packages **from the org's internal mirror**, plus the Tesseract binary:

```bash
export C4PARSE_INDEX_URL="https://<internal-pypi-mirror>/simple"
<skill-dir>/scripts/install_image_deps.sh
```
See `scripts/requirements-image.txt` and the README "Office / air-gapped setup"
section for air-gapped (wheelhouse) and pip.conf options.

## Steps
1. Identify the diagram file the user points at.
2. **Prefer a source format.** If the user only has a PNG/JPG, tell them the
   output is best-effort and ask whether a source export (draw.io/Lucidchart
   XML) exists — it makes the result trustworthy and needs no installs.
3. Run `python3 scripts/run.py <file> -o review.md`.
4. Show the user `review.md`. The bottom contains a STRIDE prompt; either run
   the analysis yourself or hand the file to their LLM.
5. If most nodes come out zone `unknown`, edit `scripts/c4parse/zones.py` to add
   the org's naming conventions, then re-run.

## Output
Markdown with: nodes grouped by trust zone, declared trust boundaries,
directional flows (sync/async) with trust-boundary crossings flagged, a
crossings summary, and a STRIDE analysis prompt.
