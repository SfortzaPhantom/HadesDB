# Hades Global server

Use Python 3.12. Run commands in the directory containing `cdn_origin.py`. The server archive includes the compiled site in `client/`. The [GitHub archive](GIT.md) includes all the Python sources. [Local reader](LOCAL.md) · [Netlify setup](DEPLOYMENT.md) · [Agent workflow](WORKFLOW.md)

## Two server modes

Extract Hades-Server.zip into a writable directory. Have the matching Global game files available on the producer machine. The Windows launchers create a virtual environment and install Python dependencies on first use. Supply the actual cache location. A path with spaces must be quoted.

```powershell
$env:HADES_CORS = 'https://your-site.netlify.app'
& '.\Start CDN.cmd' 'D:\Games\AetherGazer'
```

This starts a **data-only origin** on `127.0.0.1:48932`. Its root can return 404. Check [the catalog](http://127.0.0.1:48932/api/catalog.json) and [the events index](http://127.0.0.1:48932/api/events.json). The `client/` folder is optional in this mode. If `HADES_CORS` is omitted the launcher allows public cross-origin reads with `*`.

To serve the client and the data together, stop the first process and run `& '.\Start Server.cmd' 'D:\Games\AetherGazer'`. Open [Hades](http://127.0.0.1:48932/). The compiled `client/config.js` uses `window.HADES_CDN = "/"` for same-origin requests. No Node installation is needed to serve the compiled site.

## Manual setup and indexes

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$cache = 'D:\Games\AetherGazer'
$target = 'dist/global'
.venv\Scripts\python.exe cdn_export.py --cache $cache --region global --fetch-art --output $target --section index
.venv\Scripts\python.exe cdn_origin.py --cache $cache --region global --fetch-art --output $target --port 48932 --cors https://your-site.netlify.app
```

On Linux create the environment with `python3.12 -m venv .venv` and use `.venv/bin/python`. Pass a local absolute path to the Global data directory. Add `--client client` for the site. From a GitHub checkout run `npm ci` and `npm run netlify` first, then set the generated `dist/netlify/config.js` to `window.HADES_CDN = "/"` and pass `--client dist/netlify`. Keep `public/config.js` set to `null` for the private reader.

The index contains metadata, scripts and lookup tables. The origin resolves remaining assets from the game files, so the installation must stay accessible. The origin can also run with an empty output directory. `--fetch-art` enables full Global illustrations and backgrounds missing from the selected build's local cache. They are fetched on demand from the official resource host into `.cache/art/global/<build>/`. Omit the option on both commands for installed artwork only. Run a new export and restart the origin after a game update or media import. Choose a separate directory and public prefix for each build.

## Publish behind a pull CDN

Run the origin under a process manager. Forward a public HTTPS hostname to the loopback HTTP port through a reverse proxy. For example, this Caddyfile uses the whole domain. Replace the example hostname and point its DNS to your proxy.

```text
cdn.example.org {
    reverse_proxy 127.0.0.1:48932
}
```

If the public endpoint has a version prefix such as `/hades/global-303/`, strip that prefix before forwarding to the origin. Allow GET, HEAD and OPTIONS. Preserve Range and CORS response headers. Configure the Netlify site with the parent of `api/`. Check the [CDN contract](../AGENTS.md) and [deployment checklist](DEPLOYMENT.md). Keep the private `server.py` and the source directory off the public web root. The private server has local folder selection and import endpoints.

## Static object storage

A static CDN needs files produced by the exporter. Never upload the server ZIP as a static site. Review distribution rights, reserve disk space, and export only content you may distribute.

```powershell
.venv\Scripts\python.exe cdn_export.py --cache $cache --region global --fetch-art --output E:\Hades\global-303 --section all --originals copy --reserve-mb 8192
```

Upload the **contents of the output folder** so that `api/catalog.json` sits directly beneath the configured CDN root. The default `--originals manifest` creates a separate upload list and does not copy originals. Its three source roots are the PC asset folder, StreamingAssets for English voices, and the Hades art cache for downloaded illustrations. A limited export using `--key` or `--limit` is only a smoke test. Use a fresh directory or `--force` after changing model or image conversion.

## Media

The producer and pull origin resolve the CRI key from their selected installation automatically. The key stays on the server and is never sent to the browser. The known Global key is used when no local configuration can be verified. No site visitor needs to enter a key. An optional `HADES_HCA_KEY` override is available to the operator.

The producer uses vgmstream r2168 for HCA. Hades-Server.zip includes the Windows x64 decoder under `vendor/`. On Linux x64 and macOS, or from source, Hades downloads the matching [release archive](https://github.com/vgmstream/vgmstream/releases/tag/r2168) on first use. For offline use, place the unmodified platform ZIP in `vendor/` before starting. The producer verifies its SHA-256. After upgrading an existing static dataset, regenerate the audio and movies sections in a fresh directory or use `--force` to replace previously decoded tracks.

The hosted converter handles GLB, images and indexed models in the browser. It can download published MP4 and WAV resources. Local file audio/video processing and bank conversions use the private reader described in [Local setup](LOCAL.md#convert-files-and-game-assets). For static hosting, the `files` section generates `api/timeline/<key>.json` for timeline bundles with embedded clips. Run that section again for an older dataset to include those files. The pull origin serves the same JSON on demand.

Attach readable recordings through the local UI. Copy the versioned `movies/global/<build>/` and `audio/global/<build>/` folders to the producer if it runs elsewhere. A file such as `movies/SofdecAsset/story/story_1010910.mp4` can also mirror the logical movie path. Run these steps before restarting the origin.

```powershell
.venv\Scripts\python.exe cdn_export.py --cache $cache --region global --fetch-art --output $target --section movies
.venv\Scripts\python.exe cdn_export.py --cache $cache --region global --fetch-art --output $target --section audio
.venv\Scripts\python.exe cdn_export.py --cache $cache --region global --fetch-art --output $target --section index
```

Review `unavailable` counts. Static exports list verified MP4s in `api/movies.json`. The pull origin also lists installed USMs that it can attempt to convert on demand. The first request may take time. The origin caches decoded files under its private `.cache/decoded/` directory, outside the publish directory. A bank can expose cue names when a recording is missing or incomplete. Check a WAV and MP4 with a Range request. For example, `curl.exe -i -r 0-15 https://cdn.example.org/api/audio/KEY/0.wav` should return status 206 and `audio/wav` for an available track. Keep the decoded cache private and serve the origin behind a read-only HTTPS proxy.
