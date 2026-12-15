"""Existing mastered ranks reconcile learned IDs without resetting progress."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from test_sephira_runtime_rewards import inputs
import _ffr_sephira as pack
import _ffr_mr_migration as migration
import _ffr_field_leader as leader
import _ffr_testing as testing

ROOT=Path(__file__).resolve().parents[1]


class LearnedMigrationTests(unittest.TestCase):
    def setUp(self):
        self.catalog,self.rows,self.units=inputs()
        self.before=json.loads((ROOT/'scripts/fixtures/sephira_elemental_mr_before.json').read_bytes())

    def test_shipped_rosters_migrate_to_native_elemental_rewards_and_keep_other_progression(self):
        for key,rank,new in (('lunera',5,1364),('barusa',9,1346)):
            unit=copy.deepcopy(self.before['profiles'][key]);unit[pack.FIELD]={'version':1,'preset':key,'enabled':True}
            before=copy.deepcopy(unit);native=copy.deepcopy(self.rows)
            player,=pack.player_units([unit],self.rows.__getitem__)
            bound,=pack.bind_units([player],self.rows.__getitem__)
            self.assertEqual(bound['synchro'][rank][0],['PassiveSkill',new,-1])
            self.assertEqual(player['awakening'],before['awakening'])
            for field in ('stats','master','skills','studioAcquisition'):
                self.assertEqual(bound[field],before[field],(key,field))
            for i,tier in enumerate(bound['synchro']):
                if i!=rank:self.assertEqual(tier,before['synchro'][i])
                self.assertEqual([g for g in tier if g[0] not in ('PassiveSkill','ActiveSkill')],
                    [g for g in before['synchro'][i] if g[0] not in ('PassiveSkill','ActiveSkill')])
            self.assertEqual(unit,before);self.assertEqual(self.rows,native)
        passive={p['ID']:p for p in self.rows[pack.PASSIVE].values()}
        effects={p['ID']:p for p in self.rows[pack.EFFECT].values()}
        for identity,cost,eid,parameters in ((1364,30,1425,[3,3]),(1346,50,1419,[4,4])):
            self.assertEqual(passive[identity]['equipCost'],cost)
            self.assertEqual(passive[identity]['effectBundleList'][0]['effectId'],eid)
            self.assertEqual(effects[eid]['EffectType'],'AddElementResistance')
            self.assertEqual(effects[eid]['ParamList'][:2],parameters)
        lilith=next(u for u in self.units if u[pack.FIELD]['preset']=='lilith')
        self.assertEqual(lilith['synchro'][7][0],['PassiveSkill',1333,-1])

    def test_conflicts_are_atomic_and_later_deliberate_mr_edits_stay_edited(self):
        for key,rank in (('lunera',5),('barusa',9)):
            unit=copy.deepcopy(self.before['profiles'][key]);unit[pack.FIELD]={'version':1,'preset':key,'enabled':True}
            unit['synchro'][rank][0]=['PassiveSkill',1009,-1];before=copy.deepcopy(unit)
            with self.assertRaisesRegex(ValueError,f'MR{rank} was edited'):pack.repair_equipable_mr(unit)
            self.assertEqual(unit,before)
            unit=next(copy.deepcopy(u) for u in self.units if u[pack.FIELD]['preset']==key)
            unit['synchro'][rank][0]=['PassiveSkill',1009,-1];before=copy.deepcopy(unit)
            pack.repair_equipable_mr(unit);self.assertEqual(unit,before)
            self.assertIsNone(migration.policy([unit]))

    def test_policy_uses_actual_ids_and_requires_the_selected_reward(self):
        selected=[copy.deepcopy(u) for u in self.units if u[pack.FIELD]['preset'] in ('lunera','barusa')]
        selected[0]['id']=14103;selected[1]['id']=14130
        policy=migration.policy(selected)
        self.assertEqual({r['rank']:r['vision'] for r in policy['rules']},{9:14103,5:14130})
        self.assertEqual({(r['rank'],r['old'],r['new'],r['retire']) for r in policy['rules']},
                         {(5,1316,1364,1),(9,1333,1346,0)})
        for unit in selected:unit[pack.FIELD]['enabled']=False
        self.assertIsNone(migration.policy(selected))

    def runtime(self, setup=''):
        try:from lupa.lua54 import LuaRuntime
        except ImportError:self.skipTest('Lua 5.4 runtime is unavailable')
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute((ROOT/'scripts/fixtures/learned_mr_migration_runtime.lua').read_text())
        controls={'mrRewardMigration':{'schema':1,'rules':[
            {'vision':13530,**migration.REPLACEMENTS['lunera'],'retire':1},
            {'vision':13503,**migration.REPLACEMENTS['barusa'],'retire':0}]}}
        lua.execute('package.preload.config=function() return '+leader.lua(controls)+' end')
        if setup:lua.execute(setup)
        lua.execute((ROOT/'assets/existing_visions/payload/mr_migration.lua').read_text())
        return lua

    def test_lua_backfills_mastered_rewards_removes_old_speed_and_preserves_other_sources_and_slots(self):
        self.runtime().eval('check_case')('migrate')

    def test_native_parameter_order_is_read_from_reflection(self):
        self.runtime('reverseArguments=true').eval('check_case')('migrate')
        self.runtime('prefixedArguments=true;levels[1002][13530]=-1').eval('check_case')('migrate')

    def test_guest_records_are_not_passed_to_the_party_mastery_getter(self):
        lua=self.runtime("units[5]={UnitId=9999}; saveA.unitParameterList.ForEach=function(_,visit) for i,u in ipairs(units) do visit(i,{get=function() return u end}) end end")
        lua.execute("drain();for _,call in ipairs(rankCalls) do assert(call[1]>=1001 and call[1]<=1008) end;assert(units[5].passiveSkillIdList==nil);assert(units[1].raw.passiveSkillIdList[3]==1364)")

    def test_map_load_fallback_reconciles_when_native_apply_hook_was_bypassed(self):
        self.runtime().eval('check_case')('map-fallback')

    def test_disabled_or_unselected_other_vision_does_not_authorize_its_save_changes(self):
        self.runtime("require('config').mrRewardMigration.rules[2]=nil").eval('check_case')('wind-only')
        self.runtime("table.remove(require('config').mrRewardMigration.rules,1)").eval('check_case')('earth-only')

    def test_bounds_and_invalid_policy_refuse_all_progress_writes(self):
        lua=self.runtime('for _=1,2049 do table.insert(units[4].raw.passiveSkillIdList,1009) end')
        lua.execute("drain();assert(#units[4].raw.passiveSkillIdList==2050);assert(units[1].raw.passiveSkillIdList[1]==1316);assert(units[1].raw.equipSkillList[1]==1316);assert(logs[#logs]:find('not applied'))")
        self.runtime("require('config').mrRewardMigration.rules[1].new=99999").eval('check_case')('failure')

    def test_write_failure_rolls_back_all_units_and_both_arrays(self):
        self.runtime('failUnit=1003').eval('check_case')('failure')

    def test_broken_native_writer_is_detected_on_transient_data_before_progress_changes(self):
        self.runtime('writerBroken=true').eval('check_case')('failure')

    def test_changed_native_signature_refuses_before_any_progress_change(self):
        self.runtime('signatureBroken=true').eval('check_case')('failure')

    def test_switching_active_saves_during_planning_refuses_all_writes(self):
        self.runtime('changeSaveDuringRank=true').eval('check_case')('failure')

    def test_composed_runtime_is_staged_even_with_other_features_off(self):
        selected=[copy.deepcopy(u) for u in self.units if u[pack.FIELD]['preset'] in ('lunera','barusa')]
        settings={key:False for key in ('fieldLeader','noEncounters','autoBattle','localMap','evasionStats','practiceBattle')}
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(testing,'settings',return_value=settings):
            root=Path(temporary)
            leader.build(selected,{'ROOT':root,'rows':self.rows.__getitem__})
            payload=json.loads((root/leader.STAGE).read_bytes())
            self.assertEqual(set(payload['files']),{'enabled.txt','Scripts/config.lua','Scripts/main.lua'})
            self.assertIn('mrRewardMigration',payload['files']['Scripts/config.lua'])
            try:from lupa.lua54 import LuaRuntime
            except ImportError:self.skipTest('Lua 5.4 runtime is unavailable')
            lua=LuaRuntime(unpack_returned_tuples=True)
            lua.execute((ROOT/'scripts/fixtures/learned_mr_migration_runtime.lua').read_text())
            lua.execute('package.preload.config=function() '+payload['files']['Scripts/config.lua']+' end')
            lua.execute(payload['files']['Scripts/main.lua'])
            lua.eval('check_case')('migrate')


if __name__=='__main__':unittest.main()
