# Publish Hades on GitHub

Use **Hades-GitHub.zip** for the complete client and server source repository. Use **Hades-Netlify.zip** for a manual site deploy. Keep the two archives separate.

See [Working with AGENTS.md](WORKFLOW.md) for a task template, release checks and a guide to all packages. Keep the executable, server and Netlify ZIPs as separate GitHub release assets if distributing builds.

## First push

1. Create an empty GitHub repository named `hades` under the intended account. Choose the desired visibility. Leave GitHub's README, .gitignore and license options unchecked because the source archive already includes the project files.
2. Extract `Hades-GitHub.zip` into a **new, empty directory**. Open PowerShell in the folder containing `package.json`, `netlify.toml`, `README.md` and `AGENTS.md`. Keep game files outside the repository. The Python server, export tools and test sources belong in Git.
3. Build the client, check the package and inspect the files Git will commit. The packaging script uses the Python 3.12 standard library.

```powershell
npm.cmd ci
npm.cmd run netlify
py -3.12 tools/github_release.py
git init -b main
git add -- .gitignore README.md AGENTS.md docs/GIT.md docs/DEPLOYMENT.md docs/SERVER.md docs/LOCAL.md docs/WORKFLOW.md package.json package-lock.json netlify.toml Local Server Netlify public/index.html public/logo.svg public/config.js web "Start Hades.cmd" "Start Server.cmd" "Start CDN.cmd" requirements.txt "*.py" data tests tools
git diff --cached --stat
git status --short
```

Check for the browser, `server.py`, `cdn_export.py`, `cdn_origin.py`, all supporting Python modules, the launcher, dependencies, tests, reference tables and guides. Keep `dist/`, `.cache/`, `.venv/`, `node_modules/`, `.env`, installed game files, generated story indexes and exported CDN data out of Git. Review the diff before committing. A build without `HADES_CDN` is valid for this check.

4. Replace `YOUR-ACCOUNT` with the repository owner. If Git asks for your identity, configure your Git author name and email first. Authenticate through your Git credential manager or SSH setup. Keep access tokens out of the remote URL and all project files.

```powershell
git commit -m "Add the Hades browser, local server and CDN tools"
git remote add origin https://github.com/YOUR-ACCOUNT/hades.git
git remote -v
git push -u origin main
```

Open the repository and check that the README links resolve. Follow [the deployment guide](DEPLOYMENT.md) to connect this repository to Netlify. GitHub hosts the source. It never needs a copy of the CDN data.

## Update an existing repository

Work from a clean clone of the existing Hades repository. If it already has commits, preserve its `.git` directory and history. Copy the reviewed source changes into the clone and inspect removed files separately. When upgrading an earlier browser-only repository, include the updated `public/config.js` and run the explicit `git add` command from the first-push section after reviewing the new files. `git add -p` alone skips untracked files.

```powershell
git switch main
git pull --ff-only
git switch -c update-hades-browser
npm.cmd ci
npm.cmd run netlify
git status --short
git diff
git add -p
git diff --cached --stat
git commit -m "Update the Hades browser"
git push -u origin update-hades-browser
```

Stage any intended new files explicitly with `git add -- path/to/file` before committing. Open a pull request, test the Netlify preview with a permitted CDN origin and merge after review. Use a fresh branch name for the next update.

## Common issues

- **Remote already exists** — inspect `git remote -v`. Use the existing verified remote or clone the intended repository into a fresh directory.
- **Non-fast-forward push** — fetch and review remote history. Avoid force-pushing over other contributors' work.
- **Repository contains game files** — stop before pushing, unstage the specific paths and move the work into a clean source directory. Ignoring a file does not remove a copy from earlier commits.
- **Site builds but the catalog is empty** — for local use, follow [the server guide](SERVER.md). For a hosted build, check `HADES_CDN` and the CORS settings in [the deployment guide](DEPLOYMENT.md).
