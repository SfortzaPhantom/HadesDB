"""Package the Hades client, Python server, CDN tools, references and tests."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist' / 'Hades-GitHub.zip'
BROWSER = (
    '.gitignore', 'AGENTS.md', 'README.md', 'docs/GIT.md', 'docs/DEPLOYMENT.md',
    'docs/WORKFLOW.md', 'netlify.toml', 'package.json', 'package-lock.json',
    'Netlify/README.md', 'Netlify/release.mjs',
    'public/index.html', 'public/logo.svg', 'public/config.js', 'web/portraits.js',
    'web/app.js', 'web/archive.js', 'web/browserMovie.js', 'web/bvh.js',
    'web/chapters.js', 'web/database.js', 'web/export.js', 'web/files.js',
    'web/theme.js', 'web/theme.css',
    'web/converter.js', 'web/converter.css', 'web/convertModel.js',
    'web/model.js', 'web/source.js', 'web/stage.js', 'web/ui.js',
    'web/archive.css', 'web/database.css', 'web/export.css', 'web/hades.css', 'web/style.css',
    'web/reader.js', 'web/reader.css', 'web/expression.js', 'web/settings.js', 'web/settings.css',
    'web/events.js', 'web/events.css', 'web/gallery.js', 'web/gallery.css',
    'web/playback.js', 'web/playback.css',
)
SERVER = (
    'Local/README.md', 'Local/Start Hades.cmd', 'Server/README.md',
    'Server/Start Server.cmd', 'Server/Start CDN.cmd',
    'Start Hades.cmd', 'requirements.txt', 'docs/SERVER.md', 'docs/LOCAL.md',
    'server.py', 'converter.py', 'media_cache.py', 'inventory.py', 'archive.py', 'availability.py', 'catalog.py',
    'game_names.py', 'related.py', 'story_index.py', 'models.py', 'materials.py',
    'clips.py', 'stickers.py', 'movie_media.py', 'cutscene_export.py', 'video_export.py',
    'cdn_export.py', 'cdn_origin.py', 'tools/github_release.py',
    'tools/windows_release.py', 'Start Server.cmd', 'Start CDN.cmd', 'game_text.py', 'audio_media.py',
    'chibi_names.py', 'cri_bank.py', 'cri_keys.py', 'hca_runtime.py', 'events.py', 'gallery.py', 'local_settings.py', 'artwork.py',
)
# Archive metadata for installed game scripts is rebuilt by story_index._archive.
# Only ship the lookup tables used by the reader and their source notes.
REFERENCES = (
    'data/enemies.json', 'data/functors.json', 'data/heroes.json', 'data/forms.json',
    'data/profiles.json', 'data/sigils.json', 'data/unavailable.json',
    'data/ENEMIES.md', 'data/FUNCTORS.md', 'data/LANGUAGE.md', 'data/MOVIES.md',
    'data/PROFILES.md', 'data/SOURCES.md', 'data/STORY.md',
)
TESTS = (
    'tests/archive_browser.py', 'tests/browser_check.py', 'tests/check_actions.py',
    'tests/check_catalog.py', 'tests/check_language.py', 'tests/check_outfits.py',
    'tests/export_browser.py', 'tests/hades_browser.py', 'tests/portraits.py',
    'tests/test_clips.py', 'tests/test_export_images.py', 'tests/test_functors.py',
    'tests/test_global.py', 'tests/test_materials.py', 'tests/test_movie_media.py',
    'tests/test_related.py', 'tests/test_stickers.py', 'tests/test_story.py',
    'tests/test_video_export.py', 'tests/test_release.py', 'tests/test_media_cache.py', 'tests/media_browser.py',
    'tests/test_delivery.py', 'tests/test_audio_media.py', 'tests/test_gallery.py',
    'tests/test_chibi_names.py', 'tests/test_events.py', 'tests/test_names.py',
    'tests/global_browser.py', 'tests/test_artwork.py', 'tests/import_browser.py',
)
FILES = tuple(sorted(BROWSER + SERVER + REFERENCES + TESTS))


def package():
    OUT.parent.mkdir(exist_ok=True)
    temporary = OUT.with_suffix('.zip.part')
    try:
        with ZipFile(temporary, 'w') as archive:
            for name in FILES:
                source = ROOT / name
                if source.resolve() != source:
                    raise ValueError(f'Linked source refused: {source}')
                data = source.read_bytes()
                data.decode('utf-8')
                if name == 'public/config.js' and data.splitlines()[-1].strip() != b'window.HADES_CDN = null':
                    raise ValueError('Restore the local API default in public/config.js before packaging.')
                archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise ValueError('Invalid source archive')
        temporary.replace(OUT)
    finally:
        temporary.unlink(missing_ok=True)
    print(f'{OUT.name}: {len(FILES)} source, reference and guide files, {OUT.stat().st_size} bytes')


if __name__ == '__main__':
    package()
