# Hades file integration guide

Read this before adding game files, changing a mapping or preparing a content release. The GitHub archive includes the browser, local server, converters, CDN tools, tests and reference tables. Run the producer commands from the repository root after following [the server setup](docs/SERVER.md). The Netlify ZIP contains the compiled client only.

For setup, examples of tasks and release checks, read [Working with AGENTS.md](docs/WORKFLOW.md). Target the Global PC build. The local package accepts a cache at first launch and later through Settings. The server archive supports a data-only origin and an optional compiled client.

## 1. Identify the input

| Input | Where it belongs | How to connect it |
| --- | --- | --- |
| Published folder containing `api/catalog.json` | A separate versioned CDN prefix | Set `HADES_CDN` to the parent of `api/` and rebuild. See [deployment](docs/DEPLOYMENT.md). |
| PC cache with `AssetHash.bytes` or `assethash_*.bytes` plus keyed `.ys` files | Local data producer | Select the correct region, index the cache and generate a new CDN dataset. |
| Readable replacement for a known movie | Producer's `movies/` tree | Mirror the exact logical game path with the supported video extension. Keep the original unchanged. |
| Loose image, clip or bundle with no manifest entry | Local staging area | Obtain its logical path, matching build, ID and dependencies before attaching it to a record. Report an unresolved association if the evidence is missing. |

Keep source files read-only. Work from the selected build's manifest. Preserve filename case, original labels and leading zeroes. Keep the CN and Global inventories separate. Never infer that equal display names imply equal files. Keep the game cache, exported payloads, local database files, secrets and CDN credentials out of Git and Netlify.

## 2. Resolve a game file in the producer workspace

On Windows the reader scans flat `<key>.ys` files and sharded `<hex>/<hex>/<key>.ys` trees. The manifest can be in the asset root or its `manifests/` subdirectory. A game or launcher folder can contain `AetherGazer_Data/StreamingAssets/Windows`. A manifest by itself is insufficient.

1. Use Settings to select a populated Global cache in the local reader. Producer commands accept an explicit `--cache` root and `--region global`. Keep the PC cache read-only. Check the build before joining an adjacent Voice/en pack.
2. Start the local reader, use **Refresh index** after downloads and check the displayed region, build number and available files. The browser-only deployment has no local selector. Check the producer inventory before editing mappings.
3. In `assetHashList` the pipe-separated columns start with the game's logical path and the 32-hex cache key. `Inventory.paths` maps a logical path to an installed key. `names` reverses the lookup. `entries` describes detected data. `cabs` resolves serialized Unity dependencies. Use `asset_path(key)` for any indexed file and `file(key)` for Unity bundles.
4. For example, inspect the Hades prefab from the producer root with the following Python snippet.

```python
from inventory import Inventory

inv = Inventory(region="global")
logical = "comchar/char/1042ui_tpose.ys"
key = inv.paths.get(logical)
if key is None:
    raise SystemExit(f"Missing from {inv.source} {inv.version}: {logical}")
entry = inv.entries[key]
print(inv.region, inv.version, inv.build, logical, key, entry.get("counts"))
if not entry.get("complete"):
    raise SystemExit("Incomplete Unity bundle")
print(inv.file(key).stat().st_size)
```

A prefab can depend on a separate mesh, animation or material bundle. Check its external CAB references before concluding that it renders. A known missing base rig should leave the profile and available artwork usable. A missing dependency is never a reason to copy a similarly named file across regions.

## 3. Choose the correct mapping

| Asset | Producer code and evidence | Browser integration |
| --- | --- | --- |
| Characters and costumes | `catalog.py` groups `comchar/char/` prefabs by role, character ID, outfit and variant. Check `comchar/assets/comchar/artresources/char/hero/<code>.ys` for the base rig. `related.py` joins icons and related resources. | `web/database.js` and `web/app.js`. Preserve `kind`, `code`, `owner`, `variants`, `original`, `avatar`, `portrait` and `hasRig`. Keep `comcharq/` entries in Chibi. |
| Names | `game_names.py` uses game tables, BattleTips and readable translation pairs with identical keys. Use exact IDs for forms, skill IDs, skins, weapons, functors and sigils. | Preserve source labels for search. Mark reference fallbacks. Avoid publishing reference labels as verified official translations. |
| Stories | `story_index.py` reads literal tables. Join `CollectStoryCfg.chapter_client_id` to chapter metadata, use collection order and `StoryCfg.videoPath`. Check exact background stems and known stage IDs. | `web/archive.js` prepares links and `web/chapters.js` groups them. Keep scene IDs, line IDs and stage IDs separate. Preserve unassigned entries. |
| Images and stickers | Classify manifest paths in `archive.media_type` and build records in `archive.build`. Check the texture count. `stickers.py` reads sprite references, frame order, timings and loop information. | Publish an animated WebP only with a valid frame sequence. Keep `frameKeys` and `cover` available for PNG downloads and still view. |
| Models and motion | `models.py`, `materials.py` and `clips.py` resolve meshes and Unity AnimationClip tracks. Unity object IDs can be signed 64-bit values. | Keep object IDs as decimal strings. `web/model.js` reads the binary model and unlocked tracks. `web/bvh.js` exports the skeleton and motion JSON. Check facial morphs in JSON or GLB. |
| Global text and models | `game_text.py` resolves translation keys, matching BattleTips runs by their source text. `chibi_names.py` checks model fields. Only use descriptive references in `data/forms.json` for the exact prefab key and ID. | Keep `nameNote`, original labels, and missing-name fallbacks. Check face layers in the viewer, portraits and exports. |
| Events and gallery | `events.py` resolves activity, stage, quest and scene IDs. `gallery.py` reads handbook and world records. `artwork.py` accepts only Global background/loading keys declared by the current manifest and checks size, digest and texture count. | `web/events.js`, `web/gallery.js`, `web/reader.js`, `web/expression.js`. Keep artwork and event pages separate. Use thumbnails in lists and full art in detail views. |
| Audio | `cri_bank.py` and `audio_media.py` join ACB and AWB using the embedded header. `hca_runtime.py` decodes HCA with the CRI key and AFS2 subkey using verified vgmstream r2168. Check the WAV sample count against the HCA delay and padding or the ADX header. Keep cue names and waveform IDs distinct. | `media_cache.py` stores revision-aware WAV previews. `web/playback.js` prepares tracks automatically. Keep errors visible for missing and incomplete sources. |
| Movies | `movie_media.py` reads metadata. `cutscene_export.py` decodes CRI USM and validates the complete output. For `SofdecAsset/story/story_1010910.usm` a matching local copy can be `movies/SofdecAsset/story/story_1010910.mp4`. | The local reader and pull origin prepare MP4 previews on demand. Static exports list verified files in `api/movies.json`. Preserve original USM access when conversion fails. |

Prefer explicit game relationships. Document filename heuristics and their limits. Never execute embedded scripts. Escape labels and filenames before inserting them into HTML. Do not execute data or treat a path in a manifest as an unrestricted local filesystem path.

## 4. Generate data outside the tracked source tree

Use a separate output directory per build and region. Example commands assume the producer's configured Python 3.12 environment. The first command generates indexes and script data. The second runs a loopback origin that resolves remaining files from the same installation. Keep this process behind a read-only HTTPS proxy when used with a pull CDN.

```powershell
.venv\Scripts\python.exe cdn_export.py --region global --fetch-art --output dist/global --section index
.venv\Scripts\python.exe cdn_origin.py --region global --fetch-art --output dist/global --port 48932 --cors http://localhost:48933
```

Use identical artwork settings for index generation and the origin. Pass `--fetch-art` to include additional declared Global illustrations. Omit it for installed content only. For a fully static dataset, generate `--section all --originals copy` on storage with adequate free space. The default originals mode produces a relative upload manifest outside the publish directory. That manifest alone cannot serve downloads. Review the export's `unavailable` counts and verify outputs. `--limit` and `--key` are for targeted tests. Rerun `--section movies` after adding readable replacements, then refresh `--section index`. The browser build has no Python dependency.

## 5. Match the CDN contract

All paths below are relative to `HADES_CDN`. Use `assetURL`, `fetchData` and `readDownload` in `web/source.js`. If a route changes, update the local handler, exporter, pull origin and browser together. Keep the hosted path read-only.

| Path | Expected response |
| --- | --- |
| `api/catalog.json`, `api/profiles.json`, `api/previews.json` | Catalog with `entries` and build metadata, profile map keyed by code, array of portrait keys. All three are needed at startup. The local browser fills missing thumbnails through same-origin `POST /api/portraits/<key>`. The hosted client renders missing visible models in memory. |
| `api/archive.json`, `api/movies.json` | Archive with `media`, `tips`, `scripts`, `chapters`, `stages`, `functors` and `sigils`. The movie index is a JSON array, including `[]` when none decoded. |
| `api/hero/<code>.json`, `portraits/<key>.webp` | Related files and icons, optional rendered preview. |
| `api/script/<id>.json`, `api/script-search.json` | Ordered lines and a scene-to-line search index. Store line IDs as strings when joining. |
| `api/picture/<key>.png`, `api/preview/<key>.png`, `api/sticker/<key>.webp` | Full image, thumbnail and animated image. |
| `api/model/<key>.bin`, `api/model/<key>/<object>.bin` | Prefab or raw mesh. Four-byte little-endian JSON header length, UTF-8 header, then binary attribute buffers. |
| `api/clip/<modelKey>/<bundleKey>/<object>.json` | Animation tracks for this model. Root locking is applied in the client. |
| `api/timeline/<key>.json` | Embedded Unity AnimationClip curve banks, bindings and sampled transforms keyed by path hash. Exported in the files section. A timeline may have no embedded clips. |
| `api/texture/<key>/<object>.png`, `api/icon/<key>/<object>.png` | Texture or atlas sprite. |
| `api/files.json`, `api/contents/<key>.json` | Bundle index and object list. |
| `api/events.json`, `api/bank/<key>.json`, `api/audio/<key>/<track>.wav` | Activity array, cue and track metadata, available WAV with byte ranges. Settings, attachments and conversion requests stay local. |
| `api/movie/<key>.mp4`, `api/original/<key>.ys` | Verified movie export and original bytes. The browser recovers the logical download name. |

## 6. Verify before release

Run `.venv\Scripts\python.exe -m unittest discover -s tests` and build with `npm ci` and `npm run netlify`. Rebuild the GitHub ZIP with `py -3.12 tools/github_release.py`. Keep its file list in sync with any new source modules or tests. Preserve `window.HADES_CDN = null` in `public/config.js` for local launches. The Netlify build writes its own configuration under `dist/netlify/`. Check HTTP status, MIME type and CORS on each new route. Follow one changed entry from manifest path to key, rendered view, linked story or character and downloaded file. Check a missing dependency and a known-good entry. On the Global reference build, trace scene `101091001` to cutscene `101091002` and check stage `1010910` independently. Check English line `103000201`, event `4343601`, special form `6071`, Chibi `6001` and full illustration `S0013`. Run `tests/global_browser.py` against each deployment. Build portable and server ZIPs with `.venv/Scripts/python.exe tools/windows_release.py` after the Netlify build. Record the build, changed paths, tests, unresolved files and publication status. Use [the deployment checklist](docs/DEPLOYMENT.md) for a browser release.
