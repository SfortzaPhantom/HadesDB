"""Resolve Chibi prefabs from explicit model fields in the current game build."""
from collections import defaultdict
import re

from gallery import _table


def collect(files):
    """Return {model_code: (raw_name_or_keys, owner_code)}.

    NPC models may be reused by several characters. Keep every distinct key
    until translations are available so the caller can reject conflicting names.
    The model, not the table row ID or icon, identifies the Chibi prefab.
    """
    owners, labels = defaultdict(set), defaultdict(dict)
    for row in _table(files, 'backhomeheroskincfg'):
        match = re.fullmatch(r'(\d{4,6}m?(?:_\w+)?)_tpose', str(row.get('model')))
        hero = row.get('hero_id')
        if match and isinstance(hero, int) and hero > 0:
            owners[match[1]].add(str(hero))

    # PinballPlayerCfg uses the description column for the localized unit
    # name. The numeric row ID is a game piece, not the actor model ID.
    for row in _table(files, 'pinballplayercfg'):
        match = re.fullmatch(r'CharDorm/activity/kaligames/(\d{4})_tpose', str(row.get('model')))
        if not match:
            continue
        hero, name = row.get('hero_id'), row.get('desc')
        if isinstance(hero, int) and hero > 0:
            owners[match[1]].add(str(hero))
        elif isinstance(name, str) and name:
            labels[match[1]][name] = None

    for row in _table(files, 'backhomecustomercfg'):
        match = re.fullmatch(r'(\d{4})_tpose', str(row.get('model')))
        if match and isinstance(row.get('id'), int):
            labels[match[1]]['Dorm customer · ' + str(row['id'])] = None

    for table, field in (('backhomenpccfg', 'npc_name'), ('bloodcardgamenpccfg', 'name'),
                         ('simbusinessguestcfg', 'name'), ('idolpvenpccfg', 'name'),
                         ('snowballgameunitcfg', 'name'), ('sandplaythingcfg', 'name')):
        for row in _table(files, table):
            if table == 'sandplaythingcfg':
                match = re.fullmatch(r'QWWorld/NPC/QW_NPC_(\d{4,6}(?:_\w+)?)', str(row.get('model_path')))
            else:
                match = re.fullmatch(r'(?:CharDorm/activity/snowball/)?(\d{4,6}m?(?:_\w+)?)_tpose',
                                     str(row.get('model')))
            name = row.get(field)
            if match and isinstance(name, str) and name.strip():
                labels[match[1]][name.strip()] = None

    result = {code: ('', next(iter(ids))) for code, ids in owners.items() if len(ids) == 1}
    for code, names in labels.items():
        if code not in owners:
            result[code] = (next(iter(names)) if len(names) == 1 else tuple(names), '')
    return result
