"""Group playable Unity prefabs by role. Keep raw meshes independently addressable."""
import json
import re
from collections import defaultdict
from pathlib import Path

from inventory import ROOT
from game_names import game_names

ARCHIVE_VERSION = 5

VARIANTS = {
    "ui_tpose": "High detail", "_tpose": "Combat", "ui_main": "Lobby",
    "ui_story": "Story", "ui_display": "Showcase", "ui_light": "Lighting",
    "ui_custom": "Custom", "_story": "Story", "_display": "Showcase"
}


def profiles(inv):
    local = game_names(inv)
    data = json.loads((ROOT / 'data/profiles.json').read_text('utf-8-sig'))
    for code, profile in data.items():
        profile['originalWeapon'] = local['originals']['weapons'].get(code, '')
        if code in local['weapons']:
            profile['weapon'] = local['weapons'][code]
        for skill in profile.get('skills', []):
            skill['original'] = local['originals']['skills'].get(skill.get('id'), '')
            if skill.get('id') in local['skills']:
                skill['name'] = local['skills'][skill['id']]
    for code, title in local['skins'].items():
        data.setdefault(code[:4], {}).setdefault('skins', {})[code] = title
    for code, title in local['originals']['skins'].items():
        data.setdefault(code[:4], {}).setdefault('originalSkins', {})[code] = title
    return data


def character_art(inv, code, folders):
    for folder in folders:
        key = inv.paths.get(f'textureconfig/character/{folder}/{code}.ys')
        item = inv.entries.get(key, {})
        if item.get('complete') and item.get('counts', {}).get('28') == 1:
            return key
    return None


def catalog(inv, include_unavailable=False):
    unavailable = ROOT / 'data/unavailable.json'
    skipped = (json.loads(unavailable.read_text('utf-8-sig'))
               if unavailable.exists() and not include_unavailable else {})
    source = ROOT / 'data/heroes.json'
    names = json.loads(source.read_text('utf-8-sig')) if source.exists() else {}
    source = ROOT / 'data/enemies.json'
    enemies = json.loads(source.read_text('utf-8-sig')) if source.exists() else {}
    local = game_names(inv)
    names.update(local['heroes'])
    forms = json.loads((ROOT / 'data/forms.json').read_bytes()) if inv.region == 'global' else {}
    notes = {}
    for path, key in inv.paths.items():
        if key in forms:
            code, title, owner = forms[key]
            if path == f'comchar/char/{code}_tpose.ys':
                notes[code] = (title, owner)
    enemies.update(local['enemies'])
    ids = {Path(p).stem: p.split("/")[-2] for p in inv.paths
           if re.search(r'^comchar/.*/char/(hero|monster|npc)/\d+\.ys$', p)}
    groups = defaultdict(list)
    owners = {}
    for path, key in sorted(inv.paths.items()):
        if key in skipped and not any(cab in inv.cabs for cab in re.findall(r'CAB-[0-9a-f]{32}', skipped[key])):
            continue
        counts = inv.entries[key].get('counts', {})
        if not inv.entries[key].get('complete'):
            continue
        if not (counts.keys() & {'23', '137', '43'}):
            continue
        # Combat text uses a MeshRenderer with an empty MeshFilter until runtime.
        # Keep these bundles in Files and skip their automatic model previews.
        if path.startswith('hptips/') and not counts.keys() & {'137', '43'}:
            continue
        file = Path(path).stem
        kind, code, name, outfit, mode, rank = 'prop', file, file, '', '', 0
        m = re.fullmatch(r'comchar/char/(\d+)(.*)\.ys', path)
        if m:
            number, mode = m.groups()
            code = number if number in ids or len(number) != 6 else number[:4]
            kind = ids.get(code) or ('hero' if code.startswith('1') and len(code) == 4 else
                                     'npc' if len(code) == 5 else 'monster')
            outfit = number[len(code):]
            name = names.get(code) if kind == 'hero' else None
            if kind == 'monster':
                name = enemies.get(code)
            if kind == 'npc':
                name = local['npcs'].get(code)
            if code in local['modelNames'] and kind == 'npc':
                name = local['modelNames'][code]
            name = name or local['modelNames'].get(code)
            if kind == 'hero' and not name and code in notes:
                name, owner = notes[code]
                owners['extra', code] = owner
            name = name or f"{dict(hero='Modifier', npc='NPC', monster='Enemy')[kind]} {code}"
            if kind == 'hero' and code.startswith('6'):
                kind = 'extra'
            base = mode.split('$')[0]
            rank = (list(VARIANTS).index(base) if base in VARIANTS else 9) + (12 if '$' in mode else 0)
            mode = VARIANTS.get(base, base.strip('_') or 'Model') + (' · Naive' if '$' in mode else '')
        elif path.startswith("comcharq/") and '/assets/' not in path:
            kind = 'chibi'
            code = file.replace('_tpose', '').replace('qw_npc_', '')
            base = code.split('_')[0][:4]
            alias = '1'+base[1:] if base.startswith('9') else {'6084':'1084','6112':'1049'}.get(base,base if base.startswith('1') else '')
            direct, linked = local['chibi'].get(code, ('', ''))
            alias = linked or alias
            name = (direct or names.get(alias) or local['modelNames'].get(code)
                    or enemies.get(code) or local['npcs'].get(code) or 'Chibi ' + code)
            if re.fullmatch(r'\d{4}(?:\d{2})?m?(?:_\w+)?', code) and alias:
                owners[kind, code] = alias
            mode = Path(path).parent.name
        elif path.startswith("comchar/weapon/") or path.startswith('comchar/assets/') and '/weapon/' in path:
            kind = 'weapon'
            if path.startswith('comchar/weapon/'):
                code = file.split('ui_')[0]
                mode = "Assembly"
            else:
                number = path.split('/weapon/')[1].split('/')[0]
                code = number[:4] if number.endswith('00') else number
                mode = ('Combat' if '/battle/' in path else 'UI') + ' · ' + file
                rank = 2 if '/battle/' in path else 1
            name = names.get(code[:4], 'Weapon ' + code)
            owners[kind, code] = code[:4]
        elif path.startswith("comeffect/"):
            kind, code = 'fx', key[:8]
            subtype = Path(path).parent.name
            group = {'gpu_particlev2':'Particles II', 'gpu_particle':'Particles', 'cooperateuniqueskill':'Team Attack',
                     'lianxie_prefabs':'Combo', 'char':'Model effects'}.get(subtype,subtype)
            name = names.get(file, file).split(' · ')[0] + ' · ' + group
        elif '/assets/' in path or path.startswith(('assets/', 'combattle/ui/')):
            # Raw resources remain available in the bundle browser.
            continue
        groups[(kind, code, name)].append(dict(key=key, outfit=outfit, mode=mode or file, path=path, rank=rank))

    entries = []
    heroes = {code for kind, code, _ in groups if kind == 'hero'}
    for (kind, code, name), variants in groups.items():
        variants.sort(key=lambda v: (v['outfit'], v['rank'], v['mode']))
        entry = dict(kind=kind, code=code, name=name, variants=variants)
        if kind == 'extra' and code in notes and name == notes[code][0]:
            entry['nameNote'] = 'Reference label · matched to the Global prefab'
        elif kind in ('npc','extra','monster','chibi') and name == local['modelNames'].get(code):
            entry['nameNote'] = local['nameNotes'].get(code)
        if kind == 'hero':
            entry['avatar'] = character_art(inv, code, ('mediumicon', 'icon', 'littleicon', 'portrait'))
            entry['portrait'] = character_art(inv, code, ('portrait', 'portraitdlc')) or entry['avatar']
            # Some installations contain the prefab and UI images without the
            # corresponding mesh/animation bundle. Keep the profile accessible.
            rig = inv.paths.get(f'comchar/assets/comchar/artresources/char/hero/{code}.ys')
            entry['hasRig'] = bool(inv.entries.get(rig, {}).get('complete'))
        if kind in ('hero', 'extra', 'npc', 'monster'):
            category = {'hero':'heroes', 'extra':'heroes', 'npc':'npcs', 'monster':'enemies'}[kind]
            entry['original'] = local['originals'][category].get(code, '')
        if (owner := owners.get((kind, code))) in heroes:
            entry['owner'] = owner
        entries.append(entry)
    entries.sort(key=lambda g:(g['kind'], g['code'] != "1084", g['name'].lower(), g['code']))
    banner = character_art(inv, '1042', ('portrait',))
    return dict(entries=entries, version=inv.version, build=inv.build, files=len(inv.entries), archiveVersion=ARCHIVE_VERSION,
                region=inv.region, source=inv.source, nameSource=local['source'],
                onDemandArt=len(getattr(inv, 'art_paths', {})),
                banner=banner,
                unity=sum('cab' in i for i in inv.entries.values()),
                meshes=sum(i.get("counts", {}).get('43', 0) for i in inv.entries.values()))


def files(inv):
    return [dict(key=h, path=path, size=e['stamp'][0], counts=e.get('counts', {}))
            for path, h in sorted(inv.paths.items()) if 'cab' in (e := inv.entries[h])]
