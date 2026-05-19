---
name: document-src-folders
description: Generate or update FOLDER.md documentation in every non-trivial subdirectory under src/. Walks each folder, reads its Python files, traces dataflow (which parquets/CSVs/JSONs are read and written, which columns), maps imports between src/ subpackages, and writes a per-folder FOLDER.md describing purpose, files, dataflow, and related folders. Idempotent — updates only stale sections. Trigger on "/document-src-folders", "dokumenter src-mappene", "lag FOLDER.md for src/", or "document the src folders".
---

# document-src-folders

Generate one `FOLDER.md` per subdirectory under `src/` describing what the folder does, what its files take in / produce, and how it connects to the rest of the pipeline. **Read-only on code** — never edits Python. The only files written are `FOLDER.md` files inside `src/**`.

## Why this exists

`CLAUDE.md` describes the high-level workflow. Per-folder docs fill the gap between that overview and reading the source. They make it cheap to answer "what's in `src/labeling/`?" or "where does `aligned_features.parquet` get written?" without rereading every file.

## When to invoke

- User types `/document-src-folders`.
- User says "dokumenter src-mappene", "lag FOLDER.md for src/", "document the src folders", or asks for per-folder documentation under `src/`.
- After a refactor that moves files between `src/` subpackages and the existing FOLDER.md files are stale.

Do **not** invoke for narrow questions ("what does `align.py` do?") — use `Read` directly.

## Hard rules

- **Document only what's in the code.** No invented behaviour, no aspirational features. If a function's purpose is unclear from its body and docstring, write what the code actually does and flag uncertainty in the **Gotchas** line.
- **Skip empty / trivial folders.** If a directory contains only `__init__.py` (empty or with re-exports only) or no `*.py` files, do not write `FOLDER.md`. Record the skip in the final summary.
- **One folder = one FOLDER.md.** Files are listed only if they live directly in that folder. Subdirectories get their own FOLDER.md and are linked under **Related mapper**.
- **Idempotent.** If `FOLDER.md` already exists, parse it, compare each section against what the code currently shows, and rewrite only the sections that drifted. If everything matches, leave the file untouched and report it as "no changes needed".
- **Markdown links for file references.** Use `[filnavn.py](src/<folder>/filnavn.py)` for files and `[filnavn.py:42](src/<folder>/filnavn.py#L42)` for specific lines. Workspace-relative paths only (forward slashes).
- **Streaming restrictions are load-bearing.** If the folder is `src/streaming/` (or any folder whose code is imported by `src/streaming/`), surface this prominently — see *Streaming-marker* below.
- **Modality exclusions.** If a file references `EXCLUDED_FEATURE_PREFIXES`, `RAW_CHANNELS`, or filters by `ecg_` / `eda_` prefixes, note the ECG/EDA exclusion rule from CLAUDE.md in the **Gotchas** field.
- **No code edits.** This skill writes only `src/**/FOLDER.md`. It must not touch `.py` files, `CLAUDE.md`, or anything outside `src/`.

## Step-by-step

### 1. Enumerate folders

`Glob "src/**/"` to list every directory under `src/`. Sort by depth ascending (parents before children) so that when a parent's FOLDER.md is written, child FOLDER.md links already resolve.

For each folder, decide:
- **Skip** if no `*.py` files directly inside, or only `__init__.py` (and the `__init__.py` is empty or contains only re-exports / `__all__`).
- **Document** otherwise.

Record skipped folders for the final summary.

### 2. Per folder: read everything in scope

For each folder marked **Document**:

1. `Glob "src/<folder>/*.py"` (non-recursive — children are handled separately).
2. `Read` every file in full.
3. `Grep` from the folder for:
   - `^(from|import) ` → identifies internal (`src.*`) and external imports.
   - `read_parquet|read_csv|json\.load|open\(` → input files / formats.
   - `to_parquet|to_csv|json\.dump|\.write_text|\.savefig` → output files / artefacts.
   - `pd\.DataFrame\(|\[['\"]\w+['\"]\]` → column names produced or consumed (use sparingly; prefer reading the function body).
4. `Grep -r "from src\.<folder>" src/` and `Grep -r "import src\.<folder>" src/` → who imports this folder. Also try the relative-import form (`from \.<folder>` from `src/`).

Build a per-file model:
- **Hva** — one-sentence summary from the docstring or the function body if no docstring.
- **Inn** — function arguments, files read (with paths), columns/keys expected.
- **Ut** — return values, files written (with paths), columns/keys produced.
- **Nøkkelfunksjoner** — top-level functions/classes that look like entrypoints (called from `pipeline/`, `scripts/`, or other folders). List with `file:line` markdown links.
- **Avhengigheter** — internal `src.*` imports.
- **Gotchas** — causality (filtfilt vs sosfilt), sample-rate assumptions, baseline handling, hooks that gate this folder, modality exclusions, anything surprising.

### 3. Dataflyt across the folder

Aggregate the per-file dataflow into folder-level totals:
- **Leser:** union of all input files / parquets, with the columns the folder actually uses.
- **Skriver:** union of all output files / parquets, with the columns the folder produces.

If the folder reads `aligned_features.parquet`, list which columns it touches — not the entire schema.

### 4. Streaming-marker

If `<folder>` is `src/streaming/` or has files imported by `src/streaming/`:

Insert immediately after **Plass i pipeline** a callout block:

```markdown
> **Streaming-restriksjoner gjelder.** Ingen joint-imports, ingen `Participants.xlsx` / `markers.json` / `metadata.json` / `*_joints.json`, ingen `filtfilt` / `savgol_filter` / full-signal FFT / full-signal `find_peaks`. Håndheves av `check-no-joint-in-streaming.sh` og `check-no-filtfilt.sh`.
```

Verify (via Grep) that no file in the folder violates these rules. If a violation exists, list it under **Gotchas** with `⚠ STREAMING-BRUDD:` prefix and the offending `file:line`.

### 5. Render FOLDER.md

Use this exact structure (Norwegian headings, matching CLAUDE.md style):

```markdown
# <foldername>/

**Formål:** <1–2 setninger om hva mappen gjør i pipelinen.>

**Plass i pipeline:** <hvor i workflow den kjører — referer til CLAUDE.md sin workflow-graf.>

<streaming callout if applicable>

## Filer

### <filnavn.py>
- **Hva:** <kort beskrivelse>
- **Inn:** <argumenter, leste filer, leste kolonner, forventet schema>
- **Ut:** <returverdi, skrevne filer, produserte kolonner>
- **Nøkkelfunksjoner:** [<navn>](<sti>#L<linje>), [<navn>](<sti>#L<linje>)
- **Avhengigheter:** <interne `src.*`-imports>
- **Gotchas:** <kausalitet, sample-rate-antagelser, baseline-håndtering, hooks, modalitetseksklusjoner>

### <neste fil>
...

## Dataflyt inn/ut av mappen

- **Leser:** <fil> (kolonner: <a>, <b>, ...), <fil> (...)
- **Skriver:** <fil> (kolonner: <a>, <b>, ...), <fil> (...)

## Relaterte mapper

- **Importerer fra:** [src/<x>/](../<x>/FOLDER.md), ...
- **Importeres av:** [src/<y>/](../<y>/FOLDER.md), ...
- **Undermapper:** [src/<folder>/<sub>/](<sub>/FOLDER.md), ...
```

Omit any subsection that has no content (e.g., if nothing imports the folder, drop **Importeres av:** rather than write "ingen").

### 6. Idempotent write

For each folder:

1. If `src/<folder>/FOLDER.md` does not exist → `Write` the new content.
2. If it exists → `Read` it, then for each top-level section (`# header`, `## Filer`, `## Dataflyt inn/ut av mappen`, `## Relaterte mapper`, and each `### <filnavn.py>` block under **Filer**):
   - Compare against the freshly computed version.
   - If identical, leave alone.
   - If drifted, `Edit` only that section.
3. If a file documented in the existing FOLDER.md no longer exists in the folder, remove its `### <filnavn.py>` block.
4. If a new file exists that isn't documented, add a `### <filnavn.py>` block in alphabetical order.

Track per folder: `created`, `updated <sections>`, `unchanged`. If everything matches, do **not** rewrite the file at all.

### 7. Final summary to user

After all folders are processed, print a short report (≤25 lines):

```
Documented N folders under src/:
- src/<a>/  — created
- src/<b>/  — updated (Filer, Dataflyt)
- src/<c>/  — unchanged
- src/<d>/  — created (streaming-marker added)

Skipped M folders (no .py beyond __init__.py):
- src/<e>/
- src/<f>/

Discrepancies between code and existing FOLDER.md:
- src/<b>/FOLDER.md listed `old_func()` which no longer exists (removed)
- src/<g>/FOLDER.md missed `new_module.py` (added)

Streaming-brudd funnet: <none | list with file:line>
```

If no discrepancies and no creations, say so plainly.

## What this skill does NOT do

- Edit `.py` files, `CLAUDE.md`, configs, or anything outside `src/**/FOLDER.md`.
- Run training, plotting, or any script.
- Document `scripts/`, `tests/`, `runs/`, `inspections/`, or other top-level folders — only `src/`.
- Write a single global doc — each folder gets its own FOLDER.md.
- Fabricate behaviour. If a function's intent is unclear, describe what the code does literally and flag uncertainty.
