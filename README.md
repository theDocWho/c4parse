# c4parse

**Turn an architecture diagram into a security-analysis text document — without sending the image.**

Many orgs let developers use an LLM coding assistant (Copilot, etc.) but block
**image uploads** to the model. That makes it awkward to get an LLM to review a
C4 / cloud architecture diagram. `c4parse` converts the diagram into a compact
**data-flow-diagram (DFD) text representation** — boxes, trust zones, and
arrows-with-direction — plus a ready-made STRIDE prompt. You paste *that text*
into your assistant.

```
diagram  ──►  c4parse  ──►  architecture.md  ──►  paste into your LLM
(.mmd/.drawio/.puml/          (nodes + trust            (security review)
 .dsl/.vsdx/.svg/.png,        boundaries + flows)
 or images inside .docx)
```

> ⚠️ **Policy note.** If your org blocks images for **data-governance** reasons,
> converting to text and sending *that* may not respect the intent of the
> control — the architecture content still leaves to the same model, just
> reformatted. If the restriction is a **format/technical** limitation, text is
> a legitimate adapter. Check with whoever owns the policy before relying on
> this at work.

## Install

```bash
pip install c4parse                 # source formats (no heavy deps)
pip install "c4parse[image]"        # + raster image extraction (OpenCV/OCR)
# image extraction also needs the Tesseract binary:
#   macOS:  brew install tesseract
#   Debian: sudo apt-get install tesseract-ocr
```

Or from source:

```bash
git clone https://github.com/theDocWho/c4parse && cd c4parse
pip install -e ".[image,dev]"
```

## Usage

```bash
c4parse diagram.mmd                      # print markdown to stdout
c4parse system.drawio -o review.md       # write to a file
c4parse export.vsdx -o review.md         # Visio export (reliable)
c4parse arch.png -o review.md            # raster image (best-effort)
c4parse foo.txt -f mermaid               # force a parser

# Combine several diagrams into one handover document:
c4parse a.drawio b.vsdx c.svg -o handover.md --title "Payments handover"

# Pull diagram images out of a Word doc and convert them:
c4parse design.docx -o handover.md       # extracts word/media/* then converts
```

Then paste `review.md` / `handover.md` into your LLM assistant.

**Using GitHub Copilot?** See [GUIDE.md](GUIDE.md) for step-by-step setup
(terminal/task workflow + a local MCP server Copilot agent mode can call) that
keeps the image on your machine and only feeds text to the model.

## Two paths, very different reliability

| Path | Inputs | Reliability |
|------|--------|-------------|
| **Structured source** | Mermaid `.mmd`, draw.io `.drawio`/`.xml`, PlantUML/C4-PlantUML `.puml`, Structurizr `.dsl`, **Visio `.vsdx`** | **High** — boxes, labels, and arrow direction read directly from structured data, incl. explicit shape connections (confidence 1.0). |
| **SVG** | `.svg` | **Medium** — text labels are real (no OCR), but arrows are inferred from line endpoints/markers (confidence < 1.0). |
| **Image** | `.png` `.jpg` `.bmp` `.tif` `.gif`, images inside `.docx` | **Best-effort** — OCR + contour detection. Box text is decent; **arrow direction and connections are guesses** (confidence < 1.0) and the output is loudly flagged. Treat as a draft to correct. |

**Get a structured export whenever you can.** A flipped arrow changes the whole
threat picture. For **Lucidchart**, export to **Visio `.vsdx`** (or draw.io) — it
carries real shape connections, so c4parse reads it reliably instead of guessing
from a flattened screenshot.

### Pulling diagrams out of Confluence / Word / Lucidchart

A diagram *embedded* in a Confluence page or `.docx` is usually a flattened
PNG/EMF snapshot — the least reliable input. `c4parse design.docx` will extract
and convert those (image path), but if the diagram lives in **Lucidchart**, it is
far better to authenticate, **export the original to `.vsdx`/`.drawio`**, and run
c4parse on that. c4parse itself does **no network/auth** by design (keeps it
air-gap-safe and secret-free) — pair it with your own fetch/auth step that hands
it a file. See [GUIDE.md](GUIDE.md) for how this orchestrates with Copilot.

## What the output looks like

- **Nodes** grouped by trust zone (`client`, `public-cloud`, `internal-private-cloud`, `external-saas`).
- **Trust boundaries** declared in the diagram (subgraphs / groups / `System_Boundary`).
- **Flows** with direction, sync/async, protocol — each flow that crosses a
  trust boundary is marked **⚠️ CROSSES BOUNDARY**.
- **Trust-boundary crossings** summary — the review focus.
- A **STRIDE analysis prompt** to hand straight to the LLM.

See [`samples/gopher_holes.mmd`](samples/gopher_holes.mmd) for a worked example;
run `c4parse samples/gopher_holes.mmd` to see the full document.

## Tuning trust zones

Zone/kind tagging is keyword-based in [`c4parse/zones.py`](c4parse/zones.py).
Add your org's internal service-name patterns there (e.g. map your private-cloud
hostnames to `internal-private-cloud`) so crossings are detected accurately. If
most nodes come out `unknown`, that file is what to edit.

## As a self-contained Claude Code skill

The [`skill/`](skill/) directory is **fully self-contained** — the package code
is vendored under `skill/scripts/c4parse/`, so there is **nothing to `pip
install`** for source-format diagrams. Copy the folder and it runs:

```bash
cp -r skill ~/.claude/skills/c4parse
python3 ~/.claude/skills/c4parse/scripts/run.py diagram.drawio -o review.md
```

(It runs via plain `python3` — it does **not** run inside Copilot/VS Code.)
After editing anything under `c4parse/`, re-vendor with `bash scripts/sync_skill.sh`.

## Office / air-gapped setup

**Source formats need zero third-party packages** — only the Python standard
library. If your diagrams are draw.io/Mermaid/PlantUML/Structurizr (export them
if they aren't), you need **no installs at all** and nothing is downloaded.

The optional **raster-image** path needs `opencv-python-headless`, `numpy`,
`pytesseract`, `Pillow`, plus the **Tesseract binary**. Install the Python deps
from your **internal mirror**, never public PyPI:

```bash
# 1) point at your corporate PyPI mirror (Artifactory / Nexus / DevPI)
export C4PARSE_INDEX_URL="https://artifactory.mycorp.com/api/pypi/pypi/simple"
# optional, if the mirror uses self-signed TLS:
export C4PARSE_TRUSTED_HOST="artifactory.mycorp.com"

skill/scripts/install_image_deps.sh
```

Other situations:

- **pip already configured** for your mirror (global `pip.conf` / `PIP_INDEX_URL`)?
  Just run `python3 -m pip install -r skill/scripts/requirements-image.txt`.
- **Fully air-gapped** (no mirror, only pre-downloaded wheels)? Point at a local
  wheelhouse:
  ```bash
  export C4PARSE_FIND_LINKS=/path/to/wheels   # uses pip --no-index --find-links
  skill/scripts/install_image_deps.sh
  ```
- **Tesseract binary** is an OS package, *not* pip — get it from your internal
  yum/apt mirror or ask IT to pre-install it. Verify: `tesseract --version`.

Adjust the version pins in
[`skill/scripts/requirements-image.txt`](skill/scripts/requirements-image.txt)
to whatever your mirror actually serves.

## Limitations

- Source parsers cover the common ~80% of each syntax; very exotic constructs
  may need a tweak (PRs welcome).
- Image arrow detection has no reliable direction inference — flows are emitted
  without direction and at low confidence.
- Zone classification is heuristic; verify before making security decisions.

## License

MIT — see [LICENSE](LICENSE).
