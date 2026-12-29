"""Settings for the private loopback reader. Never exposed by the CDN origin."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from inventory import CACHE, Inventory, discover_sources


def saved():
    path = CACHE / 'settings.json'
    if path.exists():
        try:
            value = json.loads(path.read_bytes())['global']
            if isinstance(value, str):
                return value
        except (ValueError, KeyError, TypeError, OSError):
            pass
    return None


def remember(folder):
    CACHE.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=CACHE, delete=False, mode='w', encoding='utf8') as temp:
        json.dump({'global': str(folder)}, temp, ensure_ascii=False)
    try:
        Path(temp.name).replace(CACHE / 'settings.json')
    finally:
        Path(temp.name).unlink(missing_ok=True)


def open_global(folder, refresh=False):
    if not isinstance(folder, str) or not folder.strip():
        raise ValueError('Choose the installation folder or the Windows asset folder.')
    value = folder.strip().strip('"')
    if value.startswith(('\\\\', '//')) or not Path(value).is_absolute():
        raise ValueError('Choose an absolute path on this computer.')
    path = Path(value)
    if not path.is_dir():
        raise ValueError('Folder not found. Check the path or reconnect the drive.')
    try:
        inv = Inventory(path, refresh=refresh, region='global')
    except FileNotFoundError as exc:
        raise ValueError('No Global manifest found. Select the game folder, StreamingAssets or Windows.') from exc
    if not any(inv.names.get(key) == logical for logical, key in inv.paths.items()):
        raise ValueError('A manifest was found, but no matching game files are installed.')
    return inv


def detect():
    return str(discover_sources().get('global', ''))


def choose():
    # Keep Tk and its event loop out of the threaded HTTP server.
    command = ([sys.executable, '--pick-folder'] if getattr(sys, 'frozen', False)
               else [sys.executable, '-X', 'utf8', str(Path(__file__).resolve())])
    result = subprocess.run(command,
                            capture_output=True, timeout=300, text=True, encoding='utf-8',
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise ValueError('The system folder picker is unavailable. Paste the folder path instead.')
    return result.stdout.strip()


def picker():
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    if os.name == 'nt':
        root.attributes('-topmost', True)
    folder = filedialog.askdirectory(title='Aether Gazer · Global', mustexist=True, parent=root)
    sys.stdout.buffer.write(folder.encode('utf-8'))
    root.destroy()


if __name__ == '__main__':
    picker()
