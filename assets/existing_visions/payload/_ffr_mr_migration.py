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
    return {'schema': 1, 'rules': result} if result else None
