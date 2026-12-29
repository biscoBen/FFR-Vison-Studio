"""Multi-Cover uses the native Guard action clock and explicit Cover extensions.

No native offsets, runtime writes or new learned skill identities. The native
Royal Guard extension supplies the specific-effect selector; generic buff
extensions remain unchanged. Gameplay confirmation is separate from readback.
"""
import copy
import json
from pathlib import Path

SKILL = 'Skill/DT_SkillData'
EFFECT = 'Skill/DT_SkillEffectData'
PASSIVE = 'Skill/DT_PassiveSkillData'
COVER = 197840
EXTENSIONS = {1336: (19044, 197841), 1401: (19043, 197842)}
PRIVATE = {COVER, 197841, 197842}
PREFIX = 'Studio_CoverDuration_'
DESCRIPTION = ("Protect all allies for 2 turns, counted when the caster acts. "
               "Strategic Acumen and Enchanted Ring each add 1 turn.")


def source(rows, rel, identity):
    found = [(key, value) for key, value in rows(rel).items() if value.get('ID') == identity]
    if len(found) != 1:
        raise ValueError(f'Multi-Cover source {identity} is unavailable or ambiguous; recheck this game version.')
    return found[0]


def definitions(rows):
    skill_key, skill = source(rows, SKILL, 400390)
    cover_key, cover = source(rows, EFFECT, 19026)
    _, guard = source(rows, EFFECT, 1383)
    extension_key, extension = source(rows, EFFECT, 19037)
    _, royal = source(rows, EFFECT, 19027)
    def require(value):
        if not value:
            raise ValueError('Native Multi-Cover timing/extension definitions changed; recheck this game version.')
    require(cover['EffectType'] == royal['EffectType'] == 'Cover'
            and cover['statusCondition'] == 'CoverAll'
            and cover['ParamList'] == [2, 0, -1, -1, -1, 19] + [-1] * 9
            and cover['effectEndActionNum'] == 2 and cover['proceedTiming'] == 'BeginTurn'
            and cover['applyTiming'] == 'None'
            and cover['addProbability'] == cover['activationProbability'] == 100
            and cover['activationCondition']['Condition'] == 'None'
            and not cover['isUnremovable'])
    require(guard['EffectType'] == 'Deffence' and guard['proceedTiming'] == 'ActionBegin'
            and guard['effectEndActionNum'] == 1)
    require(extension['EffectType'] == 'ExtendEffectTurn'
            and extension['ParamList'] == [1, 2, 19027] + [-1] * 12
            and extension['effectEndActionNum'] == -1
            and extension['proceedTiming'] == extension['applyTiming'] == 'None'
            and extension['activationCondition']['Condition'] == 'None'
            and extension['addProbability'] == extension['activationProbability'] == 100)
    indices = [i for i, bundle in enumerate(skill['effectBundleList']) if bundle['effectId'] == 19026]
    require(len(indices) == 1)
    # Keep Multi-Cover's own two-turn duration. Borrow only Guard's action clock.
    result = {EFFECT: [{'row': PREFIX + 'Cover', 'cloneFrom': cover_key, 'set': {
        'ID': COVER, 'proceedTiming': guard['proceedTiming']}}]}
    native = {SKILL: {skill_key: {
        f'effectBundleList[{indices[0]}].effectId': COVER, 'Description': DESCRIPTION}}, PASSIVE: {}}
    for sid, (eid, private) in EXTENSIONS.items():
        key, passive = source(rows, PASSIVE, sid)
        _, generic = source(rows, EFFECT, eid)
        require(generic['EffectType'] == 'ExtendEffectTurn'
                and generic['ParamList'] == [1, 3, -1, 1 if sid == 1336 else -1] + [-1] * 11
                and generic['effectEndActionNum'] == -1)
        bundles = passive['effectBundleList']
        require(sum(b['effectId'] == eid for b in bundles) == 1)
        original = next(b for b in bundles if b['effectId'] == eid)
        require(original['TargetType'] == 'Self' and original['targetRelation'] == 'Friendlies'
                and original['passiveSkillAddTiming'] == 'SpawnUnit'
                and original['conditionData']['Condition'] == 'None')
        params = list(extension['ParamList'])
        params[2] = COVER
        params[3] = generic['ParamList'][3]
        result[EFFECT].append({'row': PREFIX + str(private), 'cloneFrom': extension_key,
                              'set': {'ID': private, 'ParamList': params}})
        empty = next((i for i, b in enumerate(bundles) if b['effectId'] == -1), None)
        require(empty is not None)
        native[PASSIVE][key] = {f'effectBundleList[{empty}].effectId': private}
    return result, native


def resolved(original, table):
    from _ffr_testing import apply_fields
    result = copy.deepcopy(original)
    for op in table.get('add', []):
        result[op['row']] = apply_fields(result[op['cloneFrom']], op['set'])
    for op in table.get('set', []):
        result[op['row']] = apply_fields(result[op['row']], op['set'])
    return result


def prepare(tables, rows):
    """Compose transactionally, refusing collisions or conflicting private edits."""
    from _ffr_testing import apply_fields
    additions, edits = definitions(rows)
    result = copy.deepcopy(tables)
    def table(rel):
        return result.setdefault(rel, {'asset': 'FFRS/Content/Datatable/' + rel, 'add': [], 'set': []})
    native_effects = rows(EFFECT)
    if any(v.get('ID') in PRIVATE or key.startswith(PREFIX) for key, v in native_effects.items()):
        raise ValueError('A Multi-Cover private effect identity is occupied in the game catalog.')
    for op in additions[EFFECT]:
        existing = [item for item in table(EFFECT)['add']
                    if item['row'] == op['row'] or item['set'].get('ID') == op['set']['ID']]
        if existing and existing != [op]:
            raise ValueError('A Multi-Cover private effect identity conflicts with another recipe.')
        if not existing: table(EFFECT)['add'].append(copy.deepcopy(op))
    staged_effects = resolved(native_effects, table(EFFECT))
    for op in additions[EFFECT]:
        wanted = apply_fields(native_effects[op['cloneFrom']], op['set'])
        if staged_effects[op['row']] != wanted:
            raise ValueError('A Multi-Cover private effect was modified by another recipe.')
    # Merge indexed fields: never replace a skill/passive's whole bundle array.
    for rel, changes in edits.items():
        staged = resolved(rows(rel), table(rel))
        for key, fields in changes.items():
            for path, value in fields.items():
                if path == 'Description': continue
                slot = int(path.split('[')[1].split(']')[0])
                current = staged[key]['effectBundleList'][slot]['effectId']
                expected = rows(rel)[key]['effectBundleList'][slot]['effectId']
                if current not in (expected, value):
                    raise ValueError('A custom Multi-Cover bundle conflicts with the duration repair: ' + key)
            table(rel)['set'].append({'row': key, 'set': copy.deepcopy(fields)})
        # A private named copy of either extender must inherit its new bundle
        # too: native add recipes clone before applying native set recipes.
        if rel == PASSIVE:
            originals = rows(rel)
            for op in table(rel)['add']:
                if op['cloneFrom'] not in changes: continue
                base = apply_fields(originals[op['cloneFrom']], op['set'])
                for path, value in changes[op['cloneFrom']].items():
                    slot = int(path.split('[')[1].split(']')[0])
                    if base['effectBundleList'][slot]['effectId'] not in (-1, value):
                        raise ValueError('A private extender copy has no repair slot: ' + op['row'])
                    op['set'][path] = value
    # Idempotent recipe generation and independent verification of an existing plan.
    for rel in edits:
        seen = set(); unique = []
        for op in table(rel)['set']:
            token = json.dumps(op, sort_keys=True, ensure_ascii=False)
            if token not in seen: unique.append(op); seen.add(token)
        table(rel)['set'] = unique
    tables.clear(); tables.update(result)
    return tables


def expected_edits(rows):
    _, edits = definitions(rows)
    return {(rel, key): fields for rel, changes in edits.items() for key, fields in changes.items()}


def verify(root, tool, usmap, rows):
    """Check actual serialized rows against the composed, independently repaired plan."""
    import _ffr_build_cache
    from _ffr_testing import check_rows
    root = Path(root)
    plans = json.loads((root / 'build/visions_mod/patch.json').read_bytes())['tables']
    operations = {}
    for rel in (SKILL, EFFECT, PASSIVE):
        matches = [p for p in plans if p['asset'] == 'FFRS/Content/Datatable/' + rel]
        if len(matches) != 1: raise ValueError('Missing or duplicate Multi-Cover table: ' + rel)
        operations[rel] = copy.deepcopy(matches[0])
    prepare(operations, rows)
    work = root / 'build/cover-duration'; work.mkdir(parents=True, exist_ok=True)
    for rel, operation in operations.items():
        target = work / (rel.split('/')[-1] + '.json')
        _ffr_build_cache.subprocess_run(tool + ['rows', str(root / 'build/visions_mod/assets' /
            (operation['asset'] + '.uasset')), str(target), '--usmap', usmap],
            check=True, capture_output=True)
        built = json.loads(target.read_text(encoding='utf-8-sig'))['rows']
        check_rows(rows(rel), built, {'add': [], 'set': []}, plan=operation)
    print('OK: serialized Multi-Cover action timing and both explicit duration extensions verified')
