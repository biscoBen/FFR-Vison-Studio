"""Restore all native MR equipables at their original gates and mastery ranks.

The reviewed allocation retains each vision's native passive count and AP
budget, all original passives, the authored healer kits and existing mechanics.
"""
import copy
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PLAN=ROOT/'scripts/fixtures/sephira_mr_restoration_plan.json'


def revise(catalog,coverage,rows):
    plan=json.loads(PLAN.read_bytes())
    if all(p['profile'].get('sephiraMrRevision',0)>=1 for p in catalog['presets'] if p['id'] in plan['awakening']):return catalog
    before={p['id']:copy.deepcopy(p) for p in catalog['presets']}
    by={p['id']:p for p in catalog['presets']}
    active={sid for _,_,sid in plan['placements']}
    destinations={sid:key for key,_,sid in plan['placements']}
    for key,rank,sid in plan['placements']:by[key]['profile']['synchro'][rank][0]=['ActiveSkill',sid,-1]
    for key,rank,sid in plan['relocations']:by[key]['profile']['synchro'][rank][0]=['PassiveSkill',sid,-1]
    for preset in catalog['presets']:
        unit=preset['profile'];key=preset['id']
        if key not in plan['awakening']:continue
        unit['awakening']=[[g for g in tier if not (g[0]=='PassiveSkill' or (g[0]=='ActiveSkill' and destinations.get(g[1])==key))]
                           for tier in unit['awakening']]
        for bonus in plan['awakening'][key]:unit['awakening'][bonus['rank']].append(['PassiveSkill',bonus['id'],-1])
        old=before[key]['profile']
        changes=[{'rank':r,'from':old['synchro'][r][0],'to':unit['synchro'][r][0]}
                 for r in (1,3,5,7,9) if old['synchro'][r][0]!=unit['synchro'][r][0]]
        def index(value):return {(g[0],g[1]):r for r,t in enumerate(value) for g in t}
        previous,current=index(old['awakening']),index(unit['awakening'])
        removed=[[r,*g] for g,r in previous.items() if current.get(g)!=r]
        added=[[r,*g] for g,r in current.items() if previous.get(g)!=r]
        assert all(g[1] in ('ActiveSkill','PassiveSkill') for g in removed+added)
        # Operations use only native IDs; private combat recipes are untouched.
        assert all(g[2] not in {int(k) for k in unit['skills']} for g in removed+added)
        preset['mrRestoration']={'version':1,'before':{f:copy.deepcopy(old[f]) for f in ('awakening','synchro')},
            'beforeAwakeningBalance':before[key]['awakeningBalance'],'mr':changes,'remove':removed,'add':added}
        unit['sephiraMrRevision']=1
        passive=[g[1] for f in ('awakening','synchro') for t in unit[f] for g in t if g[0]=='PassiveSkill']
        native={r['ID']:r for r in rows('Skill/DT_PassiveSkillData').values()}
        assert len(passive)==len(set(passive))==preset['awakeningBalance']['nativePassiveCount'],key
        cost=sum(native[s]['equipCost'] or 20 for s in passive)
        assert .8*preset['awakeningBalance']['nativeEquipCost']<=cost<=1.2*preset['awakeningBalance']['nativeEquipCost'],key
        assert all(len(t)<=8 for t in unit['awakening']),key
        preset['awakeningBalance'].update(grants=plan['awakening'][key],totalPassiveCount=len(passive),equipCost=cost)
        balance=preset['balance']
        balance.update(activeCount=sum(g[0]=='ActiveSkill' for t in unit['awakening'] for g in t),
                       passiveCount=sum(g[0]=='PassiveSkill' for t in unit['awakening'] for g in t),
                       kitCount=sum(map(len,unit['awakening'])),
                       mrActiveCount=sum(g[0]=='ActiveSkill' for t in unit['synchro'] for g in t),
                       mrPassiveCount=sum(g[0]=='PassiveSkill' for t in unit['synchro'] for g in t))
        balance['totalSkillCount']=balance['kitCount']+5
    for key in ('crystal_fina','aria'):assert by[key]['profile']==before[key]['profile']
    # Preserve native provenance and update the current canonical placements.
    def learns(p,kind,sid):
        u=p['profile']
        return any(g[:2]==[kind,sid] or (kind==g[0]=='ActiveSkill' and u['skills'].get(str(g[1]),{}).get('from')==sid)
                   for f in ('awakening','synchro') for t in u[f] for g in t)
    for entry in coverage['entries']:
        if entry['kind']=='ActiveSkill' and entry['id'] in active:
            entry['assignedTo']=next(key for key,_,sid in plan['placements'] if sid==entry['id'])
        if not learns(by[entry['assignedTo']],entry['kind'],entry['id']):
            choices=[p for p in catalog['presets'] if learns(p,entry['kind'],entry['id'])]
            assert choices,entry['id']
            origins={g['vision'] for g in entry['nativeGrants']}
            entry['assignedTo']=next((p['id'] for p in choices if p['balance']['nativeName'] in origins),choices[0]['id'])
    catalog['passiveCuration'].update(mrActiveCount=25,mrPassiveCount=125,
        distinctCount=len({g[1] for p in catalog['presets'] for t in p['profile']['synchro'] for g in t if g[0]=='PassiveSkill'}))
    coverage['status']='All 75 excluded-original MR equipables are MR rewards; all 160 original active skills and 131 passives remain learned across the complete kits.'
    runtime={'schema':1,'presets':{p['id']:{k:p['mrRestoration'][k] for k in ('version','mr','remove','add')}
                                 for p in catalog['presets'] if p.get('mrRestoration')}}
    (ROOT/'assets/existing_visions/payload/sephira_mr_restoration.json').write_text(json.dumps(runtime,indent=2)+'\n',encoding='utf-8')
    return catalog


def write_reports(catalog,coverage,english):
    """Describe the final allocation, including the equipable active rewards."""
    names={kind:{r['id']:r['name'] for r in english[key]} for kind,key in
           (('ActiveSkill','skills'),('PassiveSkill','passives'))}
    for preset in catalog['presets']:
        names['PassiveSkill'].update({int(k):v['name'] for k,v in preset['profile'].get('sephiraPassiveText',{}).items()})
    def label(g,preset):
        if preset['id']=='reberta' and g[:2]==['PassiveSkill',1442]:
            return 'Reberta’s Limit Break (1442; private label 1946 at build time)'
        return f"{names[g[0]][g[1]]} ({g[1]})"
    rewards=[g for p in catalog['presets'] for tier in p['profile']['synchro'] for g in tier]
    passive_count=sum(g[0]=='PassiveSkill' for g in rewards)
    active_count=sum(g[0]=='ActiveSkill' for g in rewards)
    lines=['# Sephira mastery reward allocation','',
        '74 of 75 individual equipable MR rewards from the 15 excluded originals are available as Sephira MR rewards: '
        '49 passives and 25 active skills. Lunera’s Speed +5% was explicitly replaced with Wind Immunity. '
        'Original active rewards retain their acquisition families except '
        'Mimic, which Ben selected for Relm at the Shantotto challenge. '
        'The remaining MR choices preserve themed transferable bonuses. The 150 odd-rank slots contain '
        f'{passive_count} passive grants and {active_count} active grants, one per rank, including Minfilia’s new Libra and Relm’s Mimic. ','',
        '129 of 131 distinct excluded-original passives remain available across the complete kits; Rikku’s '
        'Vaan-only One for the Road was explicitly replaced with Pharmacology, and Lunera’s Speed +5% '
        'was explicitly replaced with Wind Immunity at MR5. The other original MR passives stay transferable. '
        'Command/LB-bound traits remain awakening bonuses for their owners. Christine’s True Stagger stays in '
        'awakening; her transferable MR7 reward is Fill LB on Stagger. Permanent stats, AP and Spirit identities stay unchanged. ','',
        '| Vision | MR 1 | MR 3 | MR 5 | MR 7 | MR 9 |','|---|---|---|---|---|---|']
    for p in catalog['presets']:
        lines.append('| '+p['name']+' | '+' | '.join(label(p['profile']['synchro'][r][0],p) for r in (1,3,5,7,9))+' |')
    lines += ['', 'The native Spirit wrapper follows its owner’s current MR rewards, including active rewards. '
        'Awakening bonuses and permanent MR stats are not copied into the Spirit. Crystal Fina and Aria retain '
        'their reviewed kits, rewards and Spirit identities unchanged. See [the healer kits](SEPHIRA_USER_KITS.md), '
        '[the MR coverage audit](SEPHIRA_MR_COVERAGE.md), and [the restoration details](SEPHIRA_MR_RESTORATION.md).','']
    (ROOT/'docs/SEPHIRA_PASSIVE_MASTERY.md').write_text('\n'.join(line.rstrip() for line in lines),encoding='utf-8')
    plan=json.loads(PLAN.read_bytes());by={p['id']:p for p in catalog['presets']}
    originals={e['id']:e for e in coverage['entries'] if e['kind']=='ActiveSkill'}
    lines=['# Restore the original transferable MR rewards','',
        'The complete-kit audit previously counted 25 original MR active skills as covered because they were learned '
        'in awakening. Those skills were not transferable MR rewards. The revised layout restores all 25 as MR '
        'rewards without increasing the number of rewards at any rank. 49 of the 50 original passive MR rewards remain '
        'transferable; the requested Lunera Wind Immunity replaces Speed +5%. The '
        '[reproducible coverage report](SEPHIRA_MR_COVERAGE.md) records 74/75 and that one explicit omission.','',
        'Each restored active has its stock native mechanics, equip cost, MP cost, general-command membership and '
        'animation. Acquisition families match the originals except the requested Relm Mimic reward at '
        'the Shantotto challenge. Minfilia’s Throw is now MR3 instead of the original MR1, '
        'as explicitly requested alongside Libra at MR1. Saved acquisition overrides remain user choices. Rikku retains the Zidane gate.','',
        '| Original vision | Reward | MR | New MR teacher |','|---|---|---:|---|']
    from sephira_mr_layout import MR_RANK_OVERRIDES, MR_TEACHER_OVERRIDES
    for key,rank,sid in plan['placements']:
        key=MR_TEACHER_OVERRIDES.get(sid,key)
        rank=MR_RANK_OVERRIDES.get((key,sid),rank)
        origins=', '.join(sorted({g['vision'] for g in originals[sid]['nativeGrants'] if g['track']=='synchro'}))
        lines.append(f"| {origins} | {names['ActiveSkill'][sid]} ({sid}) | {rank} | {by[key]['name']} |")
    lines += ['', '## Balance and migration','',
        'Twelve original MR passive placements move to another compatible slot, retaining their native MR rank and '
        'acquisition family. Except the explicitly retired Speed +5%, original MR passives stay MR rewards. '
        '129 of 131 excluded-original passives remain learned across the kits after the approved Rikku and Lunera replacements. '
        'The new swaps remove one passive each from '
        'Minfilia and Barusa and add one each to Primm and Trance Terra, preserving the collection total. Each remains '
        'within 20% of its native passive AP budget except Lunera’s explicitly requested native-cost Wind Immunity swap '
        '(340 AP total versus Bartz’s 270). The historical restoration plan and the later requested swaps are '
        'recorded separately in `scripts/fixtures/sephira_mr_restoration_plan.json` and `scripts/sephira_mr_layout.py`. ','',
        'Trance Terra’s Fire Eater moves to awakening tier 3 and Primm MR9. Primm’s Boundless Flames moves to awakening '
        'tier4, and Terra’s Trance Apocalypse moves from tier 3 to tier 4 to keep every tier within eight slots. '
        'Relm now teaches MP Stroll at MR5 and native Mimic at MR9; Fill LB on Stagger and Stagger Power +20% '
        'move to awakening tier 4. Her total passive count and AP budget are unchanged. '
        'Lunera now teaches native Auto-Haste (1074, 30 AP) at MR9 instead of duplicating Mimic; '
        'her AP +8 and Spirit are unchanged. Her MR5 is now Wind Immunity (1364, 30 AP), replacing Speed +5%. '
        'Barusa MR9 is Earth Eater (1346, 50 AP), replacing Critical Counter, which Lilith still teaches at MR7. '
        'Relm remains the Mimic teacher at her existing Shantotto gate. '
        'Folka now teaches Water Immunity at MR7 and Water Eater at MR9, preserving her permanent AP and Spirit. '
        'Original MR rewards other than the requested Speed +5% removal remain transferable. Crystal Fina and Aria are unchanged. '
        'Private recipes, artwork, stats, permanent rewards, allocated IDs and acquisition choices are preserved.','',
        'Studio backs up and migrates untouched saved reward layouts once on loading. The build also applies the '
        'same staged migration to older configs. Previously learned Barusa Earth-imbue IDs remain defined. Edited affected MR slots or full awakening tiers '
        'are left intact and reported before building; use **Apply MR and acquisition update** after resolving '
        'the conflict. Later edits to migrated units remain user edits.','',
        '## Already-earned elemental MR rewards','',
        'Studio updates the roster separately from learned skills in a game save. After loading, the UE4SS '
        'runtime reads each permanent party member’s rank for each owned, enabled vision using '
        '`GetSynchroMasteryLevel(ID, UnitId)`. The first argument identifies the vision. The second identifies '
        'the party member. A disabled or deliberately replaced reward does not trigger this update.','',
        '- At Lunera MR5, learn Wind Immunity. Remove Speed +5% and clear its equipped slot only if the '
        'character has no other earned MR source for Speed. Studio checks the serialized mastery rewards for the '
        'current build, including Bartz MR5 and custom teachers.',
        '- At Barusa MR9, learn Earth Eater and retain Critical Counter. Mastery of Crystal Fina does not count '
        'toward Barusa.',
        '- Learned passives remain available to equip at their usual 30 and 50 AP costs. No automatic equipment '
        'changes occur beyond clearing a retired Speed slot. Unmastered ranks grant nothing.','',
        'The runtime checks the writer on transient data and verifies changes by reading back the party. If a '
        'write fails, it attempts to restore the original lists and verifies the result. If the log warns that '
        'rollback could not be verified, reload without saving. The game persists changes when you save '
        'normally. The runtime does not edit save files or poll every frame. Live-save confirmation is pending.','',
        'Native table writing/readback checks verify all 30 collection kits plus an independent Fina, Spirit owner '
        'bindings and all 25 stock active rows. Live-game equipment and balance still need playtesting.','']
    (ROOT/'docs/SEPHIRA_MR_RESTORATION.md').write_text('\n'.join(line.rstrip() for line in lines),encoding='utf-8')
    from sephira_awakening_bonuses import write_report
    write_report(catalog,names['PassiveSkill'])
