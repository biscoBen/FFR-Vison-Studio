"""Preserve the two new native skill references in the December game update.

The unversioned wire layout is verified against an exact native table and base
mapping. Internal aliases identify the preserved references, not their unknown
native property names. No animation/sound reference is replaced or interpreted.
"""
import base64
from functools import lru_cache
import hashlib
import json
from pathlib import Path

TABLE = 'extracted/legacy/FFRS/Content/Datatable/Asset/Skill/DT_SkillAsset'
MAPPING = 'extracted/Mappings.usmap'


def sha(raw): return hashlib.sha256(raw).hexdigest()


@lru_cache(maxsize=1)
def profile():
    return json.loads(Path(__file__).with_name('skill_schema_update.json').read_bytes())


def transform(raw, specification=None, *, reverse=False):
    spec = profile() if specification is None else specification
    before, after = ('mappingAfter', 'mappingBefore') if reverse else ('mappingBefore', 'mappingAfter')
    if sha(raw) != spec[before]: raise ValueError('Preserving unrecognized native mappings.')
    edits = []; shift = 0; previous_end = 0
    for entry in spec['edits']:
        offset = entry['offset']
        old = base64.b64decode(entry['before'], validate=True)
        new = base64.b64decode(entry['after'], validate=True)
        if not isinstance(offset, int) or offset < previous_end: raise ValueError('Invalid native mapping patch.')
        previous_end = offset + len(old)
        edits.append((offset + shift, new, old) if reverse else (offset, old, new))
        shift += len(new) - len(old)
    for offset, old, new in reversed(edits):
        if raw[offset:offset + len(old)] != old: raise ValueError('Native mapping patch bytes differ.')
        raw = raw[:offset] + new + raw[offset + len(old):]
    if sha(raw) != spec[after]: raise ValueError('Native mapping patch checksum mismatch.')
    return raw


def recognized(root):
    import _ffr_deck_sync as sync
    spec = profile()
    for suffix, expected in spec['nativeTable'].items():
        path = sync.checked(root, TABLE + '.' + suffix)
        if not path.is_file() or sync.sha(path) != expected: return False
    return True


def ensure(root, log=lambda _: None):
    """Update only Studio's recognized derived mapping, retaining its inverse."""
    import _ffr_deck_sync as sync
    path = sync.checked(root, MAPPING)
    if not path.is_file(): return False
    spec = profile(); raw = path.read_bytes(); digest = sha(raw)
    current = recognized(root)
    if current and digest == spec['mappingBefore']:
        desired = transform(raw)
        message = 'Updated native skill-table mappings; preserving both added source references.'
    elif not current and digest == spec['mappingAfter']:
        desired = transform(raw, reverse=True)
        message = 'Restored the base skill-table mappings for the selected extracted data.'
    else:
        return current and digest == spec['mappingAfter']
    if path.read_bytes() != raw: raise ValueError('Native mappings changed during compatibility repair.')
    sync.atomic(path, desired)
    sync.begin_build(root)
    log(message)
    return current


def resumable(root, setup, previous, identity):
    """Reuse the completed extraction behind this specific catalog failure."""
    import _ffr_deck_sync as sync
    if (previous.get('source') != 'Preparation incomplete'
            or previous.get('requestedGameIdentity') != identity or not recognized(root)):
        return False
    mapping = sync.checked(root, MAPPING)
    if not mapping.is_file() or sync.sha(mapping) not in (profile()['mappingBefore'], profile()['mappingAfter']):
        return False
    if not sync.checked(root, 'extracted/utoc_filelist.tsv').is_file(): return False
    required = [str(name).replace('\\', '/') for name in setup.REQUIRED_TABLES]
    if not all(sync.checked(root, 'extracted/legacy/FFRS/Content/Datatable/' + name + '.uasset').is_file()
               for name in required): return False
    for uid in getattr(setup, 'TEMPLATE_VISIONS', (13108, 13110, 13125)):
        for kind in ('summon', 'menu'):
            if not sync.checked(root, f'extracted/legacy/FFRS/Content/Chara/{kind}/summon{uid}/summon{uid}.uasset').is_file():
                return False
    return True
