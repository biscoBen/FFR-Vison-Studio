"""Requested Libra swaps and migrations from the actual previously shipped roster."""
import copy
import json
import unittest
from pathlib import Path
from test_sephira_runtime_rewards import inputs
from sephira_mr_layout import REWARDS, EARTH_LABEL, revise
import _ffr_sephira as pack

ROOT=Path(__file__).resolve().parents[1]

class MrLayoutTests(unittest.TestCase):
    def setUp(self):
        self.catalog,self.rows,self.units=inputs()
        self.by={p['id']:p for p in self.catalog['presets']}
        self.before=json.loads((ROOT/'scripts/fixtures/sephira_mr_layout_before.json').read_bytes())

    def old(self,key):
        unit=copy.deepcopy(self.before[key]['profile'])
        unit[pack.FIELD]={'version':1,'preset':key,'enabled':True}
        return unit

    def test_requested_layout_preserves_spirits_stats_and_tier_caps(self):
        for key,choices in REWARDS.items():
            old=self.before[key]['profile'];new=self.by[key]['profile']
            for rank,(kind,sid) in choices.items():
                self.assertEqual(new['synchro'][rank][0],[kind,sid,-1])
            for rank in range(10):
                self.assertEqual([g for g in new['synchro'][rank] if g[0] not in ('ActiveSkill','PassiveSkill')],
                                 [g for g in old['synchro'][rank] if g[0] not in ('ActiveSkill','PassiveSkill')])
            for f in old.keys()-{'awakening','synchro','sephiraMrRevision','sephiraPassiveText'}:
                expected=copy.deepcopy(old[f])
                if key=='primm' and f=='lb_custom':
                    expected['desc']=expected['desc'].replace('power of Blade Torrent','power of Moonlightbringer')
                self.assertEqual(expected,new[f],(key,f))
        primm=self.by['primm']['profile'];terra=self.by['trance_terra']['profile']
        self.assertIn(['PassiveSkill',1038,-1],terra['awakening'][2])
        self.assertIn(['PassiveSkill',1460,-1],primm['awakening'][3])
        apocalypse=next(int(s) for s,r in terra['skills'].items() if r['from']==505540)
        self.assertIn(['ActiveSkill',apocalypse,-1],terra['awakening'][3])
        self.assertTrue(all(len(t)<=8 for u in self.units for t in u['awakening']))

    def test_previous_release_migrates_atomically_once_with_custom_edits_preserved(self):
        for key in REWARDS:
            unit=self.old(key);unit['stats']['Attack']=77
            unit['studioAcquisition']={'version':1,'location':'mitra_shop','random':False,'hideSpoilers':False}
            unit['synchro'][2][0][2]=73
            if key=='trance_terra':
                source=next(s for s,r in unit['skills'].items() if r['from']==505540)
                remapped=int(source)//100*100+99
                unit['skills'][str(remapped)]=unit['skills'].pop(source)
                unit['skills'][str(remapped)]['set']['Cost']=19
                for g in unit['awakening'][2]:
                    if g[:2]==['ActiveSkill',int(source)]:g[1]=remapped
            old=copy.deepcopy(unit);pack.repair_equipable_mr(unit)
            self.assertEqual(unit['sephiraMrRevision'],self.by[key]['profile']['sephiraMrRevision'])
            for rank,(kind,sid) in REWARDS[key].items():self.assertEqual(unit['synchro'][rank][0],[kind,sid,-1])
            for f in old.keys()-{'awakening','synchro','sephiraMrRevision','sephiraPassiveText'}:
                self.assertEqual(unit[f],old[f],(key,f))
            self.assertEqual(unit['synchro'][2][0][2],73)
            if key=='trance_terra':self.assertIn(['ActiveSkill',remapped,-1],unit['awakening'][3])
            if key=='primm':self.assertEqual(unit['sephiraPassiveText']['1526'],EARTH_LABEL)
            unit['synchro'][1][0]=['PassiveSkill',1009,-1]
            final=copy.deepcopy(unit);pack.repair_equipable_mr(unit);self.assertEqual(unit,final)

    def test_conflicting_later_step_or_full_tier_leaves_everything_untouched(self):
        terra=self.old('trance_terra')
        while len(terra['awakening'][3])<8:terra['awakening'][3].append(['ActiveSkill',210220,-1])
        for unit,pattern in ((terra,'awakening slot'),(self.old('minfilia'),'MR1 was edited')):
            if unit[pack.FIELD]['preset']=='minfilia':unit['synchro'][1][0]=['PassiveSkill',1009,-1]
            before=copy.deepcopy(unit)
            with self.assertRaisesRegex(ValueError,pattern):pack.repair_equipable_mr(unit)
            self.assertEqual(unit,before)
        # Revision 0 must not partially advance to 1 if its later step conflicts.
        p=self.by['trance_terra'];old=self.old('trance_terra')
        old.update(copy.deepcopy(p['mrRestoration']['before']));old.pop('sephiraMrRevision')
        while len(old['awakening'][3])<8:old['awakening'][3].append(['ActiveSkill',210220,-1])
        before=copy.deepcopy(old)
        with self.assertRaises(ValueError):pack.repair_equipable_mr(old)
        self.assertEqual(old,before)

    def test_earth_imbue_is_named_equipable_and_old_barusa_identity_stays_defined(self):
        bound=pack.bind_units(self.units,self.rows.__getitem__)
        primm=next(u for u in bound if pack.membership(u)['preset']=='primm')
        barusa=next(u for u in bound if pack.membership(u)['preset']=='barusa')
        new=next(b['passive'] for b in primm['_sephiraBindings'] if b['passive']['set']['ID']==1945)
        self.assertEqual(new['set']['Name'],'Imbue Earth');self.assertEqual(new['set']['equipCost'],20)
        self.assertEqual(primm['synchro'][1][0],['PassiveSkill',1945,-1])
        oldid=pack.private_passive_id('barusa',1526)
        self.assertNotEqual(oldid,1945)
        self.assertTrue(any(b['passive']['set']['ID']==oldid for b in barusa['_sephiraBindings']))
        self.assertFalse(any(g[1]==oldid for tier in barusa['synchro'] for g in tier if g[0]=='PassiveSkill'))

    def test_relm_teaches_native_mimic_and_mp_stroll_and_keeps_both_old_bonuses(self):
        old=self.old('relm');before=copy.deepcopy(old)
        native=copy.deepcopy(self.rows)
        player,=pack.player_units([old],self.rows.__getitem__)
        bound,=pack.bind_units([player],self.rows.__getitem__)
        self.assertEqual(bound['synchro'][5],[['PassiveSkill',1307,-1]])
        self.assertEqual(bound['synchro'][9],[['ActiveSkill',400330,-1],
            ['BaseParameter',11,8],['MasterSkill',1352600,-1]])
        self.assertEqual(bound['awakening'][3],[['ActiveSkill',220330,-1],
            ['ActiveSkill',487621,-1],['PassiveSkill',1280,-1],['PassiveSkill',1279,-1]])
        for kind,sid in [('ActiveSkill',400330),('PassiveSkill',1307),
                         ('PassiveSkill',1280),('PassiveSkill',1279)]:
            self.assertEqual(sum(g[:2]==[kind,sid] for f in ('awakening','synchro')
                for tier in bound[f] for g in tier),1)
        mimic=next(r for r in self.rows['Skill/DT_SkillData'].values() if r['ID']==400330)
        self.assertEqual(mimic['hasUnit'],'All')
        self.assertEqual(mimic['belongCommandList'],[1])
        self.assertEqual(mimic['mimicableUnitId'],-1)
        self.assertEqual(mimic['skillAttrType'],'Mimic')
        self.assertEqual(mimic['equipCost'],40)
        self.assertEqual(mimic['Cost'],0)
        self.assertNotIn('400330',bound['skills'])
        self.assertEqual(self.rows,native,'Native mechanics and shared skill rows stay unchanged')
        self.assertEqual(old,before,'Building an older roster must not rewrite the saved config')

    def test_relm_conflicts_preserve_the_whole_saved_unit(self):
        for rank in (5,9):
            with self.subTest(rank=rank):
                unit=self.old('relm');unit['synchro'][rank][0]=['PassiveSkill',1009,-1]
                before=copy.deepcopy(unit)
                with self.assertRaisesRegex(ValueError,f'MR{rank} was edited'):
                    pack.repair_equipable_mr(unit)
                self.assertEqual(unit,before)
        unit=self.old('relm')
        unit['awakening'][3]=[['ActiveSkill',220330,-1]]*8
        before=copy.deepcopy(unit)
        with self.assertRaisesRegex(ValueError,'awakening slot'):
            pack.repair_equipable_mr(unit)
        self.assertEqual(unit,before)

    def test_lunera_teaches_native_auto_haste_with_unchanged_permanent_ap_and_spirit(self):
        unit=self.old('lunera');before=copy.deepcopy(unit)
        native=copy.deepcopy(self.rows)
        player,=pack.player_units([unit],self.rows.__getitem__)
        bound,=pack.bind_units([player],self.rows.__getitem__)
        self.assertEqual(bound['synchro'][9],[['PassiveSkill',1074,-1],
            ['BaseParameter',11,8],['MasterSkill',1353000,-1]])
        self.assertEqual(player['awakening'],before['awakening'])
        self.assertEqual(bound['master'],before['master'])
        self.assertEqual(bound['studioAcquisition'],before['studioAcquisition'])
        auto=next(r for r in self.rows[pack.PASSIVE].values() if r['ID']==1074)
        self.assertEqual(auto['equipCost'],30)
        self.assertEqual(auto['effectBundleList'][0]['effectId'],1173)
        self.assertEqual(auto['effectBundleList'][0]['passiveSkillAddTiming'],'SpawnUnit')
        self.assertEqual(self.rows,native)
        self.assertEqual(unit,before)
        teachers=[p['id'] for p in self.catalog['presets'] if any(
            g[:2]==['ActiveSkill',400330] for tier in p['profile']['synchro'] for g in tier)]
        self.assertEqual(teachers,['relm'])

    def test_lunera_custom_mr9_is_preserved_and_post_update_edits_stay_user_edits(self):
        unit=self.old('lunera');unit['synchro'][9][0]=['PassiveSkill',1009,-1]
        before=copy.deepcopy(unit)
        with self.assertRaisesRegex(ValueError,'MR9 was edited'):
            pack.repair_equipable_mr(unit)
        self.assertEqual(unit,before)
        unit=self.old('lunera');pack.repair_equipable_mr(unit)
        unit['synchro'][9][0]=['ActiveSkill',400330,-1]
        before=copy.deepcopy(unit);pack.repair_equipable_mr(unit)
        self.assertEqual(unit,before)

    def test_folka_swap_is_atomic_keeps_ap_and_spirit_and_preserves_conflicting_edits(self):
        unit=self.old('folka');before=copy.deepcopy(unit)
        native=copy.deepcopy(self.rows)
        player,=pack.player_units([unit],self.rows.__getitem__)
        bound,=pack.bind_units([player],self.rows.__getitem__)
        self.assertEqual(bound['synchro'][7],[['PassiveSkill',1367,-1]])
        self.assertEqual(bound['synchro'][9],[['PassiveSkill',1348,-1],
            ['BaseParameter',11,8],['MasterSkill',1350700,-1]])
        self.assertEqual(player['awakening'],before['awakening'])
        self.assertEqual(bound['master'],before['master'])
        self.assertEqual(bound['studioAcquisition'],before['studioAcquisition'])
        self.assertEqual(unit,before)
        self.assertEqual(self.rows,native)
        for rank in (7,9):
            changed=self.old('folka');changed['synchro'][rank][0]=['PassiveSkill',1009,-1]
            snapshot=copy.deepcopy(changed)
            with self.assertRaisesRegex(ValueError,f'MR{rank} was edited'):
                pack.repair_equipable_mr(changed)
            self.assertEqual(changed,snapshot)
        player['synchro'][7][0]=['PassiveSkill',1009,-1]
        snapshot=copy.deepcopy(player);pack.repair_equipable_mr(player)
        self.assertEqual(player,snapshot)

if __name__=='__main__':unittest.main()
