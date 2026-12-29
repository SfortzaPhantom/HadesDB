"""Resolve the Global client's literal localization IDs from its own Unity tables."""
import re
import struct
import warnings
from threading import RLock
from difflib import SequenceMatcher


_lock = RLock()
_key = re.compile(r'[a-fA-F0-9]{32}')


def _read(inv, index_key, language_key):
    from models import Library
    lib = Library(inv)
    tables = {}
    for ref in lib.bundle(language_key).container.values():
        obj = ref.deref()
        if obj.type.name != 'MonoBehaviour':
            continue
        data = obj.read_typetree()
        if isinstance(data.get('translates'), list):
            tables[data['fileName']] = data['translates']
    if not tables:
        return {}
    result = {}
    for ref in lib.bundle(index_key).container.values():
        obj = ref.deref()
        if obj.type.name != 'MonoBehaviour':
            continue
        for row in obj.read_typetree().get('keyToTranslateFileIdData', ()):
            values = tables.get(row['translateFileName'], ())
            index = row['translateIndex']
            if not isinstance(index, int) or not 0 <= index < len(values):
                continue
            text = values[index]
            if not isinstance(text, str) or not text:
                continue
            # The script writes the literal bytes of the two little-endian IDs as hex.
            code = struct.pack('<QQ', row['hash1'], row['hash2']).hex()
            if result.setdefault(code, text) != text:
                result[code] = ''  # Never choose arbitrarily between conflicting rows.
    return result


def load_text(inv, lang='en'):
    """Return exact key -> text mappings. Cache per inventory, never between builds."""
    index = inv.paths.get('i18ntranslate/fileiddata.ys')
    table = inv.paths.get(f'i18ntranslate/translate/{lang}.ys')
    if not index or not table:
        return {}
    with _lock:
        if not hasattr(inv, '_localized_text'):
            inv._localized_text = {}
        if lang not in inv._localized_text:
            try:
                inv._localized_text[lang] = _read(inv, index, table)
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,
                    EOFError, struct.error) as error:
                warnings.warn(f'Cannot read {lang} localization: {error}', RuntimeWarning)
                inv._localized_text[lang] = {}
        return inv._localized_text[lang]


def resolve_text(value, translations):
    """Preserve direct literals. Do not display unresolved localization IDs."""
    if not isinstance(value, str):
        return ''
    return translations.get(value.lower(), '') if _key.fullmatch(value) else value


def aligned_dialogue(source, native, english):
    """Validate whole runs against the client, including repeated dialogue.

    Config has numeric IDs, the two BattleTips translation arrays share row
    positions. A missing translation row must not shift the rest of the script.
    """
    if not source or not native or len(native) != len(english):
        return {}
    matcher = SequenceMatcher(None, [text for _, text in source], native)
    result = {}
    for left, right, count in matcher.get_matching_blocks():
        if count < 2 and count != len(source):
            continue
        for offset in range(count):
            code, original = source[left+offset]
            translated = english[right+offset]
            if original and translated and original == native[right+offset]:
                result[code] = translated
    return result


def battle_dialogue(inv, source):
    from models import Library
    lib = Library(inv)
    def values(lang):
        key = inv.paths.get(f'i18ntranslate/translate/{lang}.ys')
        if not key:
            return []
        for ref in lib.bundle(key).container.values():
            obj = ref.deref()
            if obj.type.name == 'MonoBehaviour' and 'battletips' in obj.peek_name().lower():
                data = obj.read_typetree()
                if data.get('fileName') == 'BattleTips':
                    return data['translates']
        return []
    try:
        return aligned_dialogue(source, values('zh_cn'), values('en'))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, EOFError, struct.error) as error:
        warnings.warn(f'Cannot read BattleTips localization: {error}', RuntimeWarning)
        return {}
