---
name: c4parse
description: Convert a C4 / cloud architecture diagram (Mermaid, draw.io, PlantUML, Structurizr DSL, or a PNG/JPG image) into a data-flow-diagram text document for LLM security analysis — without sending the image. Use when the user wants to security-review an architecture diagram, extract services/flows/trust-boundaries from a diagram, or turn a diagram into text for an LLM.
---

# c4parse

Turn an architecture diagram into a security-analysis text document.

## When to use
- The user has an architecture/C4 diagram and wants a security (STRIDE) review.
- The user needs the diagram as **text** (e.g. their LLM blocks image uploads).
- The user wants services, flows, or trust boundaries extracted from a diagram.

## How to run

The skill shells out to the `c4parse` CLI. Ensure it is installed
(`pip install -e .` from the c4parse repo, or `pip install c4parse`).

```bash
c4parse <diagram-file> -o review.md
```

- Source formats are reliable: `.mmd .mermaid .drawio .xml .puml .plantuml .dsl`
- Raster images are best-effort and need `pip install "c4parse[image]"` plus the
  Tesseract binary: `.png .jpg .jpeg .bmp .tif .gif`
- Force a parser with `-f {mermaid,drawio,plantuml,structurizr,image}` if
  auto-detection fails.

## Steps
1. Identify the diagram file the user is pointing at.
2. **Prefer a source format.** If the user only has a PNG/JPG, tell them the
   output is best-effort (arrow direction is guessed) and ask whether a source
   export (draw.io/Lucidchart XML) exists.
3. Run `c4parse <file> -o review.md`.
4. Show the user `review.md`. The bottom of the file contains a STRIDE prompt;
   either run the analysis yourself or hand the file to their LLM.
5. If most nodes come out zone `unknown`, suggest editing `c4parse/zones.py` to
   add their org's naming conventions, then re-run.

## Output
A markdown document with: nodes grouped by trust zone, declared trust
boundaries, directional flows (sync/async) with trust-boundary crossings
flagged, a crossings summary, and a STRIDE analysis prompt.
