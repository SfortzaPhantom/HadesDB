# Deploy Hades to Netlify with a separate CDN

The site and its content have independent releases. Netlify serves the browser. The CDN serves a versioned database, generated media and downloads. The browser never scans the visitor's computer. The site uses hash routes and needs no server-side routing or Netlify Functions.

The [GitHub package](GIT.md) also contains the Python server and CDN utilities. Use them on the machine with the game files. Only the files in `dist/netlify/` belong in the site deploy. For a local-only installation or a new content export, start with the [server guide](SERVER.md).

The server package includes `Start CDN.cmd` for a data-only origin. [Server instructions](SERVER.md) · [Contributor workflow](WORKFLOW.md)

## Catalog previews

The browser reads `api/previews.json` and loads the listed WebP files from `portraits/`. When a visible card has no preview or character artwork, the browser can render the model using the existing model and texture endpoints. This requires WebGL and the matching model dependencies. The result stays in the current page.

To publish ready-made previews, open the local reader with the same Global build and keep its tab visible while it fills `.cache/portraits/`. Run the index export again to copy the available WebPs and refresh `api/previews.json` together.

## 1. Prepare the content endpoint

Obtain the public HTTPS address of a published Hades dataset from the content operator. For example, with `https://cdn.example.org/hades/global-303`, the catalog must be readable at `https://cdn.example.org/hades/global-303/api/catalog.json`. Use the **parent of `api/`** for `HADES_CDN`. Replace all example domains in this guide.

- Use a separate prefix for each region and build. Keep the last working prefix available for rollback.
- Serve a complete static export or a CDN backed by the compatible read-only origin. A folder containing just indexes and a few sample models needs an origin to supply missing resources.
- Allow cross-origin `GET`, `HEAD` and `OPTIONS` from the site's exact origin, including the scheme. For public, credential-free assets, `Access-Control-Allow-Origin: *` is also possible. Allow `Range` and expose `Content-Length`, `Content-Range` and `Accept-Ranges`. Support HTTP 206 for seeking and return HTTP 404 for absent files. Allow the local testing and preview origins separately as needed.
- Serve JSON as `application/json`, PNG as `image/png`, WebP as `image/webp`, MP4 as `video/mp4`, WAV as `audio/wav` and binary models and originals as `application/octet-stream`. Keep path case and filenames intact. An HTML fallback for a missing JSON file breaks the client.
- The CDN address is public in `config.js`. Supply no credentials, signed query string, fragment or private path. Review permissions for the contents before publication. CORS controls browser access, not who can download public files.

See [AGENTS.md](../AGENTS.md) for the file layout, IDs and data checks. Leave the address unset until an endpoint exists. The unconfigured build displays a setup message and cannot show the catalog.

## 2. Choose a deployment method

### Git-connected site

1. Push the extracted source using [the Git guide](GIT.md).
2. In Netlify, import the GitHub repository as a new project. Use the repository root as the base and `main` as the production branch.
3. Keep the settings from [netlify.toml](../netlify.toml). The build uses Node.js 22, runs `npm run netlify` and publishes **`dist/netlify`**.
4. Set the build environment variable `HADES_CDN` to the HTTPS content folder. Check the deployment context if production and previews should use different data.
5. Deploy and complete the checks below. Changing the environment variable requires a new build because the build writes its value into `config.js`.

See [Netlify build configuration](https://docs.netlify.com/build/configure-builds/overview/).

### Manual deploy

Extract **Hades-Netlify.zip** into an empty folder. Edit the extracted `config.js` before uploading. Keep the result as valid JavaScript.

```js
window.HADES_CDN = "https://cdn.example.org/hades/global-303"
```

Upload the folder containing `index.html`, `config.js`, `app.js`, `app.css`, `logo.svg`, the fonts and `_headers` through Netlify's manual deploy interface. These files belong at the site root. The source archive, CDN tree and local reader stay out of the upload. A manual upload skips the build, so changing a Netlify build variable alone will have no effect.

### Build a configured ZIP locally

Use this option to produce a new ZIP from the browser source. From the folder containing `package.json`, run the following in PowerShell.

```powershell
npm.cmd ci
$env:HADES_CDN = 'https://cdn.example.org/hades/global-303'
npm.cmd run netlify
npx.cmd --yes serve@14 dist/netlify -l 48933
```

Open [localhost](http://localhost:48933/). Stop the preview with Ctrl+C. Upload `dist/netlify` or extract the generated `dist/Hades-Netlify.zip` for a manual deploy. A rebuild replaces the generated configuration. For a local-only CDN, `http://127.0.0.1:48932` is accepted during testing. Never use a loopback address in a public release.

## 3. Verify the deployment

Replace both URLs below. The first request should return the configured public address. The second should return HTTP 200, JSON and a matching CORS header. The last request prints the actual region, version, build and file count.

```powershell
$site = 'https://your-site.netlify.app'
$cdn = 'https://cdn.example.org/hades/global-303'
curl.exe -fsS "$site/config.js"
curl.exe -fsSI -H "Origin: $site" "$cdn/api/catalog.json"
Invoke-RestMethod "$cdn/api/catalog.json" | Select-Object region,version,build,files
```

1. Open a fresh browser session. Confirm the region shown in Characters. Check the Network panel for failed requests or unexpected HTML responses.
2. Test the profile, model, textures, clip playback and a download. On the Global reference build, try `#profile/hero/1042`.
3. Open `#archive/chapters?book=Chapter+9` and move from scene `101091001` to its cutscene. An original USM can be present without an MP4. Only advertise MP4s listed in `api/movies.json`.
4. Visit `#archive/sticker?series=Animated` and save an animated WebP. Test a ZIP and a model MP4 in a browser with H.264 WebCodecs support.
5. Check a narrow screen, refresh a deep link and verify that the browser reads content from the CDN without sending conversion requests to Netlify.

## Updates and rollback

Publish and validate assets under a new CDN prefix before switching the browser to that prefix. Rebuild the Git-connected site or update the manual `config.js` and redeploy. Keep mutable indexes and configuration on short cache lifetimes. If the release fails, restore the previous Netlify deploy together with its original CDN prefix. A site rollback cannot recover a deleted dataset.
