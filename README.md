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
(.mmd/.drawio/                (nodes + trust            (security review)
 .puml/.dsl/.png)              boundaries + flows)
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
c4parse diagram.mmd                 # print markdown to stdout
c4parse system.drawio -o review.md  # write to a file
c4parse arch.png -o review.md       # raster image (best-effort)
c4parse foo.txt -f mermaid          # force a parser
```

Then paste `review.md` into your LLM assistant.

## Two paths, very different reliability

| Path | Inputs | Reliability |
|------|--------|-------------|
| **Source** | Mermaid `.mmd`, draw.io `.drawio`/`.xml`, PlantUML/C4-PlantUML `.puml`, Structurizr `.dsl` | **High** — boxes, labels, and arrow direction are read directly from structured data (confidence 1.0). |
| **Image** | `.png` `.jpg` `.bmp` `.tif` `.gif` | **Best-effort** — OCR + contour detection. Box text is decent; **arrow direction and connections are guesses** (confidence < 1.0) and the output is loudly flagged. Treat as a draft to correct. |

**Get a source file whenever you can.** draw.io and Lucidchart both export XML
trivially, and a flipped arrow changes the whole threat picture.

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

## As a Claude Code skill

A thin wrapper lives in [`skill/SKILL.md`](skill/SKILL.md). Copy the `skill/`
directory into `~/.claude/skills/c4parse/` to invoke it from Claude Code. (It
shells out to the same CLI — it does **not** run inside Copilot/VS Code.)

## Limitations

- Source parsers cover the common ~80% of each syntax; very exotic constructs
  may need a tweak (PRs welcome).
- Image arrow detection has no reliable direction inference — flows are emitted
  without direction and at low confidence.
- Zone classification is heuristic; verify before making security decisions.

## License

MIT — see [LICENSE](LICENSE).
