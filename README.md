# Hades · Aether Gazer Global

Hades is an unofficial browser for the Global PC edition of Aether Gazer, created by [sfortzaphantom](https://github.com/SfortzaPhantom). Explore characters and outfits, inspect 3D models and animations, read stories and events, and browse the gallery. The interface and primary story text are in English.

## Download

Choose the Windows reader for personal use, the server for a self-hosted site, or the Netlify client for a site backed by a separate CDN. The packages use game data from your own Global PC installation or a compatible published dataset.

| Edition | Download | SHA-256 | Setup |
| --- | --- | --- | --- |
| **Local** · Portable Windows reader | [Hades-Local.zip](https://github.com/SfortzaPhantom/HadesDB/releases/download/local-v1.1.0/Hades-Local.zip) | [Checksum](https://github.com/SfortzaPhantom/HadesDB/releases/download/local-v1.1.0/SHA256SUMS.txt) | [Local guide](docs/LOCAL.md) |
| **Server** · Data origin and compiled browser | [Hades-Server.zip](https://github.com/SfortzaPhantom/HadesDB/releases/download/server-v1.1.0/Hades-Server.zip) | [Checksum](https://github.com/SfortzaPhantom/HadesDB/releases/download/server-v1.1.0/SHA256SUMS.txt) | [Server guide](docs/SERVER.md) |
| **Netlify** · Browser for a separate CDN | [Hades-Netlify.zip](https://github.com/SfortzaPhantom/HadesDB/releases/download/netlify-v1.1.0/Hades-Netlify.zip) | [Checksum](https://github.com/SfortzaPhantom/HadesDB/releases/download/netlify-v1.1.0/SHA256SUMS.txt) | [Deployment guide](docs/DEPLOYMENT.md) |

These downloads are for **Hades v1.1.0**, tested with Global PC 2.23.303 (build 303). See [GitHub Releases](https://github.com/SfortzaPhantom/HadesDB/releases) for release notes and earlier versions.

### Automatic previews

Local starts rendering missing model thumbnails when you open a connected cache. Keep the tab visible while it builds the WebP files in `.cache/portraits/`. Cards on screen take priority. Server and Netlify use published previews when available and render missing visible models in the browser. See [local setup](docs/LOCAL.md#browse-content) and [hosted previews](docs/DEPLOYMENT.md#catalog-previews).

## Quick start

### Local

1. Extract the entire archive into a writable folder and run `Hades.exe`. The Windows runtime is included.
2. Open [the local reader](http://127.0.0.1:48931/) and choose **Browse** or **Find installation**. Select the Global launcher, game folder or cache containing a manifest and keyed `.ys` files.
3. Click **Connect**. Use **Settings** to change the folder and **Refresh index** after the game downloads new files.

The reader keeps game files read-only. It can fetch missing illustrations from the official resource host into `.cache/art/`. Use `Hades.exe --offline` to restrict artwork to installed files. Global CRI audio and cutscenes are decoded automatically for previews and downloads. See the [local reader guide](docs/LOCAL.md#browse-content) for cache and key settings.

### Server

Extract the archive and install Python 3.12. Run one of these commands from the extracted directory in PowerShell, replacing the example path with your Global installation.

```powershell
& '.\Start Server.cmd' 'D:\Games\AetherGazer'
```

This serves the browser and data together at [127.0.0.1:48932](http://127.0.0.1:48932/). For a separate Netlify site, run the data-only origin instead.

```powershell
$env:HADES_CORS = 'https://your-site.netlify.app'
& '.\Start CDN.cmd' 'D:\Games\AetherGazer'
```

Set `HADES_CORS` to your site's origin. Both modes use port 48932. To serve a public CDN, put the origin behind a [read-only HTTPS proxy](docs/SERVER.md#publish-behind-a-pull-cdn).

### Netlify

The client needs a public HTTPS data endpoint. Use the directory containing `api/` as the CDN URL. Check that `api/catalog.json` loads from that address and that the CDN allows requests from your Netlify site.

- **Manual deploy** — Extract the ZIP, set `window.HADES_CDN` in `config.js` and upload the extracted files to Netlify.
- **Git deploy** — Connect this repository, set `HADES_CDN` in Netlify and use the repository root. [netlify.toml](netlify.toml) runs `npm run netlify` and publishes `dist/netlify`.

## Explore

- **Story** opens the chapter directory. Click a scene to read. Use Space or the arrow keys to advance, R for the log, U to hide controls, I for automatic reading, S for available voice cues and M for music. Reading positions are saved per build in the browser. Lines follow game IDs. Scripts are never executed, so interactive choices, 3D staging and branching are approximated.
- **Events** groups activity pages, scenes, stages, missions, rewards and illustrations by game ID. Event pages include a JSON export. Content is an archive, not a calendar of active offers.
- **Gallery** contains Modifier Dossier, Opponent Intel, Sigil, Story, Music Dossier, Functor, Worldview and Illustrations. Open a picture for the full PNG and click to zoom. A thumbnail is identified if the full version cannot load.
- **3D Viewer** supports clips, camera controls, model parts, expressions and exports. The reader uses available game materials. Some prefabs have no face texture or lack a unique character name. Descriptive model labels and dialogue-based matches are marked.

## Credits

The game provides the assets, IDs and localization tables. [Mimir.cat](https://mimir.cat/) and [Skuld DB](https://aethergazer.nagami.moe/modifier) supplied reference profiles and equipment information. [BWiki](https://wiki.biligame.com/dhmmr/index.php?title=筛选页面:修正者筛选&oldid=22493), [aethergazer.top](https://aethergazer.top/设定/角色id表) and [Pocket Gamer](https://www.pocketgamer.com/aether-gazer/tier-list/) helped cross-check names and IDs. See the [source notes](data/SOURCES.md) for details.

[Encore](https://encore.moe/character?lang=en) inspired the character catalog and 3D viewer. [WGAA Archive](https://wgaa-archive.com/en) inspired the media browser.

## Rebuild

The [Local](Local/README.md), [Server](Server/README.md) and [Netlify](Netlify/README.md) folders contain edition-specific entry points. All three share the browser in `web/` and `public/`.

From the repository root on Windows, install Python 3.12 with Tcl/Tk and Node.js 22. For a local checkout, run `Start Hades.cmd`. To test and build all packages, run the following commands.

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

The build writes the three distribution ZIPs and the complete source archive, `Hades-GitHub.zip`, under `dist/`. Keep your cache, local configuration, unpublished data and credentials outside source control. Review distribution rights before hosting any game data.

[Contributor workflow](docs/WORKFLOW.md) · [Integration guide](AGENTS.md) · [GitHub packaging](docs/GIT.md)
