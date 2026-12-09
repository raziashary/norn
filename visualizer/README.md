# Norn visualizer

A local app over a synthetic Norn store. It shows what the research pilot does: write a record, recall it with the
source sentence it came from, correct it, read the store as it stood on an earlier day, deny a record and erase it
from the live store, and see what the project measured and kept. It is a thin client: it holds no evidence authority
and calls the same command-line entry point (`norn.cli.execute`) that `norn` runs.

The look follows the Palladion UI (warm dark neutrals, one terracotta accent, serif headings), so the two projects
read as one family.

| Part | What it does |
|---|---|
| `norn_visualizer/engine.py` | Builds each command's arguments, runs it, and returns Norn's own JSON or its error envelope. Keeps a list of record ids, never text |
| `norn_visualizer/server.py` | Standard-library HTTP server on `127.0.0.1`: static files and a small JSON API. No new dependency |
| `norn_visualizer/research.json` | The ten research rows on the Research view, each pointing at its evidence id |
| `web/` | Plain HTML, CSS and JavaScript modules. No build step |
| `demo/` | The recording and rendering scripts for the demo video |
| `tests/` | Tests that drive the server over HTTP against a throwaway store |

## Run it

From the repository root, with the project's environment:

```powershell
.venv/Scripts/python.exe visualizer/serve.py
```

Open `http://127.0.0.1:8766`. The first screen creates an empty demo store under `visualizer/.runtime/`. Stop the
server with Ctrl+C.

What it does not do: call a model, read `.env` or any credential, or send anything off the machine. The server checks
the `Host` header and wants an `X-Norn-UI` header on every POST, so a web page you happen to have open cannot drive it.

## The four views

- **Memory.** Add a record (one sentence, who, a relation and a value). A record's source bytes, digest and ids open
  under *Show source*. *Correct this record* writes a new record that supersedes the old one; the old one stays.
- **Recall.** Ask a question and pick the day to read the store as of. The right panel shows how many records
  survived each stage. After a write the index is behind; the page says so and offers *Build index*, as Norn's
  `STALE` and `DEGRADED` states do.
- **Privacy.** Pick a record, search the store files for its text, deny access, erase, and search again. The search
  counts a term's occurrences in every file of the live store and of the backups.
- **Research.** What the project asked, measured and kept, null results included.

## What erasing does and does not do

`purge` erases what a denial names from the **live store**. Identifiers and digests stay. Norn writes a backup first,
and that backup still holds the text, so the second scan shows matches in backups. Disk blocks the file system may
keep are not overwritten. Norn never reports a physical purge as complete, and this page does not either.

## Tests

```powershell
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider visualizer/tests
```

The full repository suite (`tests/`) does not collect these; they run on their own.

## Record the demo video

The recipe is Palladion's: drive the real UI through Chrome's DevTools Protocol, then render a composition frame by
frame with ffmpeg. It needs Node 22+, Google Chrome and ffmpeg, and adds no dependency to any project.

```powershell
.venv/Scripts/python.exe visualizer/serve.py
node visualizer/demo/capture.mjs
node visualizer/demo/render.mjs --stills 8,30,60
node visualizer/demo/render.mjs
node visualizer/demo/render.mjs --gif
```

`capture.mjs` starts from an empty demo store (it resets only a store this tool created) and records each segment.
`render.mjs` holds the storyboard (`STORY`) and writes `docs/media/norn-demo.mp4`, which `docs/media/.gitignore`
keeps out of git. Stop the server when you are done.
