# Hades for Windows

## Connect a Global cache

1. Extract the complete Hades-Local.zip into a writable folder. Keep Hades.exe, _internal, public and data together. Start **Hades.exe** and leave the console open. If using the GitHub source archive, install Python 3.12 and Node.js with npm, then run **Start Hades.cmd**.
2. Open [the local reader](http://127.0.0.1:48931/). Click **Browse**, paste an absolute path, or use **Find installation**. You can select the launcher, game directory, `AetherGazer_Data\StreamingAssets\Windows` or a standalone cache. A compatible folder contains `AssetHash.bytes` or `assethash_en_*.bytes` and the corresponding `.ys` files, flat or sharded. A matching English voice pack under `StreamingAssets\Voice\en` is recognized automatically.
3. Click **Connect**. A first scan can take several minutes. To start without game files, choose **Skip for now**. Later use the **Settings** gear in the header or **Open settings** on the empty library screen. In **Global cache folder**, use **Browse** or type a new path and click **Save folder**. **Disconnect** clears the selection and leaves the game untouched.
4. After the game downloads files, use **Refresh index** in the catalog. If the drive changes, choose a new folder in Settings. The saved path lives under `.cache/settings.json` alongside the reader. A command-line `--cache` path or environment variables `HADES_GLOBAL` and `AG_CACHE` take precedence on startup.

## Browse content

- **Catalog previews** start building in the background when the reader opens a connected cache. Keep the tab visible while it renders. Cards on screen take priority. Hades saves the 384 × 384 WebP files under `.cache/portraits/` by model key and reuses them after restart. A missing rig can still show the game's character art.
- [Story](http://127.0.0.1:48931/#archive/chapters) saves progress for this build in the browser. Use the arrow keys for dialogue, R for the log and language selector, U to hide the interface and I for auto advance. S plays available voice cues and M controls available music.
- [Events](http://127.0.0.1:48931/#archive/events) lists story events, stages, activities, missions, rewards and art. **Event JSON** saves a single entry.
- [Gallery](http://127.0.0.1:48931/#archive/gallery) includes Worldview, Music Dossier, Opponent Intel and Illustrations. Open an image to load the full artwork and click it to zoom. Missing illustrations and backgrounds can download from the official Global resource host into `.cache/art/global/<build>/`. For installed artwork only, run `Hades.exe --offline`.
- Opening a sound bank or cutscene automatically prepares its WAV or MP4 preview. Downloads use the same converted files. Seeking uses HTTP byte ranges. Selected banks and movies also export as converted files in ZIP downloads, with a `media-report.json` describing failures.
- Hades automatically resolves the Global CRI key for the selected installation. It checks available local CRI configuration against installed USM video and falls back to the known Aether Gazer Global key. AWB subkeys are applied where applicable. No key entry is needed for the supported build. Advanced installations can override the key with `HADES_HCA_KEY` in decimal or `0x` hexadecimal. An incorrect key can produce invalid audio.
- Hades-Local.zip includes the verified vgmstream r2168 decoder in `vendor/vgmstream-win64.zip`. Keep that file alongside Hades.exe for offline HCA playback. Source checkouts fetch the matching decoder from the [upstream release](https://github.com/vgmstream/vgmstream/releases/tag/r2168) on first use and check its SHA-256 before extraction.
- Converted files are cached under `.cache/decoded/<region>/<build>/`. They are regenerated when the source, key or decoder revision changes. This directory contains generated previews and can be removed while Hades is stopped. Game files remain read-only.
- **Attach audio** and **Attach video** remain available for replacement copies. Validated attachments live separately under `audio/global/<build>/<key>/<track>.wav` or `movies/global/<build>/<key>.mp4` and are preserved across restarts.

## Convert files and game assets

Open **Converter** (the two arrows in the header). With no installation, choose **Skip for now** and open **Converter** on the empty library screen. Drag files into the dialog or use **Choose files**. Select the output for each item. A single item downloads directly. Multiple items produce a ZIP with a `report.json` listing each result and any errors. The queue holds up to 64 sources and the combined ZIP is limited to 384 MiB. Convert larger files individually.

- **Game models** searches by name or ID. Choose the outfit and variant, add it to the queue and select **All clips** to include all linked animations in GLB. The viewer's **Export** also supports the active animation, visible parts and current pose.
- **GLB 2.0** accepts self-contained files up to 384 MiB. The glTF ZIP includes the original scene, skin, animation and texture data. OBJ exports static geometry only. PNG renders a transparent still. MP4 renders the selected animation or a six-second orbit at 30 fps without audio.
- **Cutscenes** includes story videos and character scans. Opening an entry prepares an H.264 MP4 with separate AAC audio streams. A USM, MP4, MKV, WebM or IVF can also be converted through the file converter. Select WAV, FLAC or MP3 to extract one audio stream. The local converter accepts a single input up to 1 GiB and decodes up to 128 MiB of PCM per track.
- **Sound banks** supports individual tracks and **All tracks** ZIPs. For loose CRI banks, select the ACB and its matching AWB together. An uploaded ACB can also find its installed AWB when its bytes match the selected Global installation. The converter checks the AFS2 header, preserves wave IDs and cue names in `manifest.json`, and reports skipped waveforms. An AWB alone exports its waves using their IDs. The same formats are available for loose WAV, FLAC, MP3, OGG, M4A, AAC, ADX and HCA.
- **Timelines** exports embedded Unity AnimationClips as JSON. It includes the source curve banks, bindings and sampled transform tracks with path hashes. This is motion data for use with a compatible rig, without the game's scene logic or effects.
- **Images** supports PNG, JPEG, BMP and WebP stills. Use the archive's animated WebP download for animated stickers.

Uploads are temporary. Incomplete or unsupported streams display an error and are never published as complete files.

## Troubleshooting

If another instance occupies the default port, stop that instance or run `Hades.exe --port 48935`. Press Ctrl+C in the server console to stop the reader. A hosted deployment has no cache selector. Use [the server guide](SERVER.md) for a CDN and [the contributor guide](WORKFLOW.md) for changes to AGENTS.md.
