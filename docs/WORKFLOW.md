# Using AGENTS.md with Hades

[AGENTS.md](../AGENTS.md) is the repository's technical guide for contributors and coding agents. It records asset relationships, the data contract and the checks required for a release. Keep it at the repository root with its exact name. The site does not execute this document.

## Pick the right workspace

| Goal | Guide | Starting point |
| --- | --- | --- |
| Maintain the repository | [GitHub](GIT.md) | Extract Hades-GitHub.zip into a clean folder and open the directory containing AGENTS.md, README.md, package.json and server.py. |
| Use a local installation | [Local setup](LOCAL.md) | Run Hades.exe from Hades-Local.zip, or Start Hades.cmd from a checkout. Choose a cache in Settings. |
| Run a complete site | [Server setup](SERVER.md) | Extract Hades-Server.zip and use Start Server.cmd. The compiled site is under client/. |
| Serve data to a pull CDN | [Origin setup](SERVER.md) | Run Start CDN.cmd from the server package with the path to your Global cache. It serves data only. |
| Publish to static storage | [Static export](SERVER.md#static-object-storage) | Generate a complete content directory for the chosen build and inspect the unavailable counts. |
| Publish the browser | [Netlify setup](DEPLOYMENT.md) | Set the content root in config.js for a manual deploy or set HADES_CDN for a Git build. |

## Give an agent a reproducible task

1. Open the source repository in Codex. Ask the agent to read the root AGENTS.md and the relevant setup guide. Use the source checkout for changes and a separate writable folder for generated content.
2. Specify Global, the client version, build, record ID, expected behavior and a control example. Include the logical asset path if known. A screenshot is useful for visual checks. Use game tables, manifests or serialized links to confirm identity.
3. Request an inventory check before edits. The agent should trace the record to the actual game key and verify the feature in the browser. Ask for the tested build, changed files, results and unresolved associations.
4. Review the diff, a neighboring record and a missing-resource case. A skipped test needs a separate explanation. Keep backups of any existing deployment when switching content prefixes.

### Example request for a model fix

> Read AGENTS.md and docs/SERVER.md. For Global 293/303, verify model 6071 and Chibi 6001 against their exact prefabs and dependencies. Check the face in the viewer and in the catalog portrait. Mark inferred names, preserve original IDs, add regression tests and report the changed files.

### Example request for a cache update

> Read AGENTS.md. Reindex the selected Global cache and compare chapter, event and full illustration counts with the previous build. Check English line 103000201, scene 938011001 and the transition from 101091001 to 101091002. Prepare the content in a fresh directory, test the site against a local CDN origin and rebuild the archives. Leave publication to the repository owner.

## Maintain the guide

- Put enduring instructions in the relevant section of AGENTS.md. For each mapping, record the source table, ID type, fallback behavior and a known-good test. Keep machine-specific reports in docs/reports/.
- If a route changes, update the local reader, exporter, read-only origin and browser together. Check extensions, MIME types, CORS and Range. Bump schema versions when generated data changes and regenerate into a separate directory.
- Add new source files, guides, tests and permitted reference tables to tools/github_release.py. Commit their documentation together with the code. Review the staged file list before publishing. Keep game caches, credentials, imported media and generated datasets outside Git.

## Verify the release

Follow the [build sequence](../README.md#rebuild). For an interactive smoke test, start the local reader and use Python with Playwright and Chromium.

```powershell
py -3.12 -m pip install playwright
py -3.12 -m playwright install chromium
py -3.12 tests/global_browser.py --url http://127.0.0.1:48931 --shots docs/reports/global
```

Repeat with the server and Netlify preview URLs. Check the separate CDN in the browser network panel. Test first-run settings and attachments on a **fresh disposable copy** of the portable package. The following example assumes that copy is in a new directory named smoke. Run the second command in a separate terminal and leave the program running while testing.

```powershell
.venv\Scripts\python.exe tests/import_browser.py --fixture --folder .cache/test-global
.\smoke\Hades.exe --no-open --port 48935
py -3.12 tests/import_browser.py --url http://127.0.0.1:48935 --folder .cache/test-global
```

The fixture creates a two-file synthetic installation. The browser test skips setup, reconnects in Settings, attaches a WAV and a sample movie, downloads the MP4 and verifies that the two originals are unchanged. Run it in a fresh folder each time. Publish only the source archive contents to Git. The other packages can be attached separately to a GitHub release.
