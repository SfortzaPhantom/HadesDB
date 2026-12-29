# Hades Server

Extract **Hades-Server.zip** into a writable directory. Supply the path to the Global game installation when you run a launcher. Both modes use the read-only origin on port 48932.

- [Start CDN.cmd](Start%20CDN.cmd) serves the data for a separate client. Set `HADES_CORS` to the client's origin.
- [Start Server.cmd](Start%20Server.cmd) serves the data and the compiled site in `client/`.

From a source checkout, use the [server guide](../docs/SERVER.md#manual-setup-and-indexes) to run `cdn_origin.py` with a compiled client or generate an index with `cdn_export.py`. For a hosted client, see [Netlify](../Netlify/README.md).
