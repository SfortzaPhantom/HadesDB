# Hades Netlify

For a Git-connected site, keep the repository root as the base directory. Set `HADES_CDN` to the public HTTPS directory containing `api/`. The root [netlify.toml](../netlify.toml) runs `npm run netlify` and publishes `dist/netlify`.

For a manual deployment, extract **Hades-Netlify.zip**, set `window.HADES_CDN` in the extracted `config.js` and upload the extracted files. The [build script](release.mjs) packages the shared browser from `web/` and `public/`.

See the [deployment guide](../docs/DEPLOYMENT.md) for CORS and verification. Use [Hades Server](../Server/README.md) to provide the data.
