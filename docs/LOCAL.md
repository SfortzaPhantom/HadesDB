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
- Open [Sound banks](http://127.0.0.1:48931/#archive/audio), select an individual recording and click **Attach audio**. Use **Attach video** in [Cutscenes](http://127.0.0.1:48931/#archive/video). Readable files are validated and saved separately under `audio/global/<build>/<key>/<track>.wav` or `movies/global/<build>/<key>.mp4`. Existing attachments are preserved. To change one, stop Hades and back up the corresponding attachment outside those folders before reimporting.

On Global 293/303 the original HCA tracks were protected and the USM and embedded ADX streams did not decode completely. Use a readable copy for playback. The original download remains available where installed.

## Troubleshooting

If another instance occupies the default port, stop that instance or run `Hades.exe --port 48935`. Press Ctrl+C in the server console to stop the reader. A hosted deployment has no cache selector. Use [the server guide](SERVER.md) for a CDN and [the contributor guide](WORKFLOW.md) for changes to AGENTS.md.
