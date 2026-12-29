# Hades

Hades is an unofficial browser for Aether Gazer Global on PC. Explore characters and outfits, inspect 3D models and animation clips, read chapters and events, or browse the in-game gallery. The interface and primary story text are in English. No game installation, exported content, local settings or private CDN credentials ship with the application.

## Run from a checkout

- For the local reader on Windows, run `Start Hades.cmd` and select your Global cache in Settings.
- For a data-only origin, run `Start CDN.cmd` with the Global cache path. To serve the site from the same origin, follow the [server setup](docs/SERVER.md#manual-setup-and-indexes) or use the server package below.
- For a Git-connected Netlify site, set `HADES_CDN` to the public HTTPS directory containing `api/`. The build publishes `dist/netlify`. See the [deployment guide](docs/DEPLOYMENT.md).

## Choose a package

| Archive | Contents | First step |
| --- | --- | --- |
| Hades-GitHub.zip | Complete source, local reader, server, media converters, exporters, references and tests | Run `Start Hades.cmd` with Python 3.12 and Node.js installed. |
| Hades-Local.zip | Portable Windows reader with a bundled runtime and compiled site | Extract everything into a writable folder and run `Hades.exe`. |
| Hades-Server.zip | Read-only CDN origin, prepared client in `client/`, source and tools | Run `Start CDN.cmd` for data only or `Start Server.cmd` for data and site. |
| Hades-Netlify.zip | Compiled client with editable `config.js` | Set `window.HADES_CDN` to the HTTPS content root before deployment. |

[Local setup](docs/LOCAL.md) · [Server and export](docs/SERVER.md) · [Netlify](docs/DEPLOYMENT.md) · [GitHub](docs/GIT.md) · [Integration guide](AGENTS.md) · [Working with AGENTS.md](docs/WORKFLOW.md)

## Local reader

Open [Hades](http://127.0.0.1:48931/) after launching the reader. Choose **Browse**, paste an absolute cache path, or use **Find installation**. You can skip the first dialog and connect later using the gear in the header. The reader accepts a Global launcher, installation, Windows asset folder or standalone cache with a matching manifest and keyed `.ys` files. A manifest alone is insufficient. Use **Refresh index** after downloads.

Game assets stay read-only. Missing full-size Global illustrations and backgrounds can be fetched on demand from the official resource host. They are checked against the selected manifest and cached under `.cache/art/`. Launch with `--offline` for installed artwork only. Readable media attached through the local UI stays under `movies/` or `audio/`. Protected or incomplete recordings remain unavailable unless a compatible copy is provided.

## Explore

- **Story** opens the chapter directory. Click a scene to read. Use Space or the arrow keys to advance, R for the log, U to hide controls, I for automatic reading, S for available voice cues and M for music. Reading positions are saved per build in the browser. Lines follow game IDs. Scripts are never executed, so interactive choices, 3D staging and branching are approximated.
- **Events** groups activity pages, scenes, stages, missions, rewards and illustrations by game ID. Event pages include a JSON export. Content is an archive, not a calendar of active offers.
- **Gallery** contains Modifier Dossier, Opponent Intel, Sigil, Story, Music Dossier, Functor, Worldview and Illustrations. Open a picture for the full PNG and click to zoom. A thumbnail is identified if the full version cannot load.
- **3D Viewer** supports clips, camera controls, model parts, expressions and exports. The reader uses available game materials. Some prefabs have no face texture or lack a unique character name. Descriptive model labels and dialogue-based matches are marked.

## Rebuild

Run the following from the source directory on Windows. The separate Windows packager also needs PyInstaller and a Python installation with Tcl/Tk.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m unittest discover -s tests
npm.cmd ci
npm.cmd run netlify
py -3.12 tools/github_release.py
.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.venv\Scripts\python.exe tools/windows_release.py
```

All packages are written under `dist/`. Keep your cache, local configuration, unpublished data and credentials outside source control. Review distribution rights before hosting any game data.
