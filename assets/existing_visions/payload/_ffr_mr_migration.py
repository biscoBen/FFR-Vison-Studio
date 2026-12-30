"""Scope learned-reward reconciliation to the two explicitly revised MR slots."""
import _ffr_sephira as sephira

REPLACEMENTS = {
    'lunera': {'rank': 5, 'old': 1316, 'new': 1364, 'retire': True},
    'barusa': {'rank': 9, 'old': 1333, 'new': 1346, 'retire': False},
}


def policy(units):
    result = []
    for unit in units:
        member = sephira.membership(unit)
        swap = REPLACEMENTS.get(member['preset']) if member else None
        if swap is None:
            continue
        # Post-update deliberate MR edits do not authorize changing a save to
        # the bundled reward. Disabled/native/party entries are excluded too.
        if (not member.get('enabled', True) or unit.get('native') or unit.get('party')
                or len(unit.get('synchro', [])) <= swap['rank']
                or ['PassiveSkill', swap['new'], -1] not in unit['synchro'][swap['rank']]):
            continue
        identity = unit['id']
        if type(identity) is not int or identity <= 0:
            raise ValueError('An MR migration vision has an invalid identity.')
        result.append({'vision': identity, **swap, 'retire': int(swap['retire'])})
    if len({r['vision'] for r in result}) != len(result):
        raise ValueError('An MR migration vision identity is duplicated.')
    result.sort(key=lambda rule: (rule['rank'], rule['vision']))
    return {'schema': 2, 'rules': result} if result else None


def runtime_policy(units, mr_rows):
    """Use this build's serialized grants, including native and custom teachers."""
    config = policy(units)
    if not config:
        return None
    if not mr_rows:
        raise ValueError('Missing verified mastery rewards for the learned MR update.')
    rewards = {}
    for row in mr_rows.values():
        vision, rank = row['ID'], row['Level']
        if (type(vision) is not int or vision <= 0 or type(rank) is not int
                or not 0 <= rank <= 9 or (vision, rank) in rewards):
            raise ValueError('Invalid or duplicate mastery rank in the verified reward table.')
        rewards[vision, rank] = {g['params'][0] for g in row['detailData']
                                 if g['parameterType'].split('::')[-1] == 'PassiveSkill'}
    for rule in config['rules']:
        if rule['new'] not in rewards.get((rule['vision'], rule['rank']), ()):
            raise ValueError('The learned MR update does not match the built mastery rewards.')
    # Learned passives carry no source ID. Preserve Speed and its equipped
    # slot whenever the character earned it from any remaining MR tier.
    config['speedSources'] = [{'vision': vision, 'rank': rank}
                              for (vision, rank), grants in sorted(rewards.items()) if 1316 in grants]
    return config
