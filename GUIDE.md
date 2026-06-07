# Using c4parse with GitHub Copilot

This guide shows how to run c4parse alongside **GitHub Copilot** (VS Code /
JetBrains) so you can get an LLM security review of an architecture diagram
**without uploading the image** — which your org has blocked.

> **Honest framing first.** Copilot does **not** have a drop-in "skill" format
> like Claude Code does. There is no file you drop in to add a Copilot command.
> What you *can* do is run c4parse **locally** to turn the diagram into text,
> then let Copilot read that text. The image never leaves your machine; only the
> extracted text is given to the model. Two ways to wire that up are below —
> start with Option A.

> **Policy reminder.** If images are blocked for **data-governance** reasons,
> sending the extracted *text* may still be against the spirit of that control
> (the architecture content reaches the same model). If it's a **format/technical**
> limit, text is a fine adapter. Confirm with whoever owns the policy.

---

## Prerequisites (one-time)

You need **Python 3.10+** and the c4parse skill folder on your machine.

```bash
# from wherever you keep tools:
git clone https://github.com/theDocWho/c4parse
# (or copy just the c4parse/skill/ folder if cloning is blocked)
```

**No `pip install` is required** for source-format diagrams (draw.io, Mermaid,
PlantUML, Structurizr) — that path uses only the Python standard library. The
optional PNG/JPG path needs extra packages from your internal mirror; see the
[README "Office / air-gapped setup"](README.md#office--air-gapped-setup).

> **Tip:** Export your C4 diagrams from draw.io / Lucidchart as `.drawio`/XML.
> The source path is reliable (exact arrow direction) and needs zero installs.
> The image path guesses arrows and needs Tesseract — use it only as a fallback.

Throughout, replace `ABSOLUTE_PATH_TO` with where the repo lives, e.g.
`/Users/you/tools` or `C:\tools`.

> **On Windows?** Commands below use `python3` (macOS/Linux). On Windows use the
> `py` launcher and backslash paths instead — see
> [Windows notes](#windows-notes) for the exact equivalents.

---

## Option A — Terminal / VS Code Task (works everywhere, no extension)

This is the simplest, most robust path. It works in any locked-down environment.

### A1. Generate the text

In the VS Code (or JetBrains) integrated terminal:

```bash
python3 ABSOLUTE_PATH_TO/c4parse/skill/scripts/run.py path/to/diagram.drawio -o review.md
```

This writes `review.md` — nodes grouped by trust zone, directional flows with
trust-boundary crossings flagged, and a ready-made STRIDE prompt at the bottom.

**Optional one-click task:** copy
[`examples/vscode/tasks.json`](examples/vscode/tasks.json) into your workspace's
`.vscode/tasks.json` (edit the path), then run
**Terminal → Run Task… → "c4parse: convert diagram"**. It prompts for the file
and writes `review.md`.

### A2. Hand it to Copilot

Open Copilot Chat and reference the file:

```
#file:review.md  Perform the security review described at the bottom of this file.
```

(`#file:` attaches the file's text. In JetBrains, just open `review.md` and ask
Copilot Chat to "review the open file for security issues per the STRIDE prompt
at the end.")

That's it — Copilot now reviews your architecture as text. No image involved.

---

## Option B — Local MCP server (Copilot agent mode calls c4parse directly)

VS Code Copilot **agent mode** can call local **MCP** tools. With this, you can
just say *"convert and review this diagram"* and Copilot runs c4parse itself.
The server is pure Python stdlib, so it runs with **no installs** for source
formats and stays fully local/air-gapped.

> Requires a VS Code version with Copilot **agent mode + MCP** support (VS Code
> 1.99+, 2025-era Copilot). If your org pins an older Copilot, use Option A.

### B1. Register the server

Copy [`examples/vscode/mcp.json`](examples/vscode/mcp.json) to your workspace's
`.vscode/mcp.json` and set the path:

```json
{
  "servers": {
    "c4parse": {
      "type": "stdio",
      "command": "python3",
      "args": ["ABSOLUTE_PATH_TO/c4parse/skill/scripts/mcp_server.py"]
    }
  }
}
```

(To enable it for *all* workspaces instead, add the same `servers` block via the
**MCP: Open User Configuration** command.)

### B2. Use it

1. Open Copilot Chat and switch the mode selector to **Agent**.
2. Confirm the tool is available (the tools picker lists `c4parse /
   convert_diagram`).
3. Ask, for example:

   ```
   Use c4parse to convert /path/to/diagram.drawio, then do a STRIDE security
   review of the result, focusing on the trust-boundary crossings.
   ```

Copilot calls the `convert_diagram` tool, gets the text back, and reviews it.
The diagram is read and parsed locally; only the text enters the conversation.

### Verify the server independently (optional)

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{}}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 | python3 ABSOLUTE_PATH_TO/c4parse/skill/scripts/mcp_server.py
```

You should see an `initialize` result and a `tools/list` containing
`convert_diagram`.

---

## JetBrains (IntelliJ etc.)

Copilot for JetBrains has no MCP/agent tool support today, so use **Option A**:
run `run.py` in the IDE terminal, open `review.md`, and ask Copilot Chat to
review the open file. You can add an *External Tool*
(Settings → Tools → External Tools) that runs
`python3 .../skill/scripts/run.py $FilePath$ -o $ProjectFileDir$/review.md` to
make it one click.

---

## Windows notes

Office machines are often Windows, where a few things differ. Use the **`py`
launcher** instead of `python3`, and Windows-style paths.

Verify Python first (PowerShell or Command Prompt):

```powershell
py --version       # should print 3.10+   (if 'py' is missing, try: python --version)
```

### Option A on Windows

Run the converter (PowerShell or `cmd`):

```powershell
py C:\tools\c4parse\skill\scripts\run.py C:\path\to\diagram.drawio -o review.md
```

Then in Copilot Chat: `#file:review.md  Perform the security review at the bottom.`

### Option B on Windows — MCP config

In `.vscode/mcp.json`, set the command to `py` and **use forward slashes** (JSON
treats `\` as an escape, so backslashes must be doubled — forward slashes are
simpler and work fine on Windows):

```json
{
  "servers": {
    "c4parse": {
      "type": "stdio",
      "command": "py",
      "args": ["C:/tools/c4parse/skill/scripts/mcp_server.py"]
    }
  }
}
```

The `tasks.json` example takes the same change: `"command": "py"` and a
forward-slash path to `run.py`.

### Verify the MCP server (PowerShell)

The `printf` smoke test is Unix-only. PowerShell equivalent:

```powershell
@(
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{}}}'
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
) | py C:\tools\c4parse\skill\scripts\mcp_server.py
```

You should see an `initialize` result and a `tools/list` containing
`convert_diagram`.

### Optional image deps on Windows (internal mirror)

The `install_image_deps.sh` shell script won't run in PowerShell — install
directly instead:

```powershell
$env:C4PARSE_INDEX_URL = "https://artifactory.mycorp.com/api/pypi/pypi/simple"
py -m pip install --index-url $env:C4PARSE_INDEX_URL `
  -r C:\tools\c4parse\skill\scripts\requirements-image.txt
# self-signed TLS on the mirror? add:  --trusted-host artifactory.mycorp.com
# fully air-gapped wheelhouse instead:  --no-index --find-links C:\path\to\wheels
```

The **Tesseract binary** on Windows comes from your internal software
portal/MSI (not pip); after installing, ensure its folder is on `PATH` (or set
`pytesseract.pytesseract.tesseract_cmd`). Verify: `tesseract --version`.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No such file` / wrong path | Use an absolute path to `run.py` / `mcp_server.py`. |
| Most nodes show zone `unknown` | Add your org's service-name patterns to `skill/scripts/c4parse/zones.py`, re-run. |
| `.png/.jpg` errors about missing deps | Install the optional image extras from your internal mirror (README), incl. the Tesseract binary. |
| Arrows look wrong (image input) | Expected — the image path guesses direction. Export the diagram source (.drawio) and re-run. |
| MCP tool not listed in Copilot | Ensure agent mode is selected and your Copilot/VS Code is new enough; otherwise use Option A. |

---

## Which should I use?

- **Just want it to work, today, anywhere:** Option A.
- **Want Copilot to invoke it conversationally and you have a recent VS Code:**
  Option B.
- **JetBrains:** Option A.
