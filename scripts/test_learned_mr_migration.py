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

    def build_inputs(self):
        selected=[]
        rows=copy.deepcopy(self.rows['Item/Vision/DT_VisionSynchroMasteryData'])
        for key,identity in (('lunera',13530),('barusa',13531)):
            profile=next(u for u in self.units if u[pack.FIELD]['preset']==key)
            selected.append(dict(profile,id=identity))
            rule=migration.REPLACEMENTS[key]
            rows[key]={'ID':identity,'Level':rule['rank'],
                       'detailData':[{'parameterType':'PassiveSkill','params':[rule['new'],-1]}]}
        return selected,rows

    def test_readback_includes_native_bartz_and_respects_replaced_and_custom_teachers(self):
        selected,rows=self.build_inputs()
        self.assertEqual(migration.runtime_policy(selected,rows)['speedSources'],[{'vision':13105,'rank':5}])
        bartz=next(row for row in rows.values() if row['ID']==13105 and row['Level']==5)
        bartz['detailData'][0]['params']=[1009,1316]
        rows['custom']={'ID':14789,'Level':7,'detailData':[
            {'parameterType':'eVisionMasteryParameterType::PassiveSkill','params':[1316,-1]}]}
        rows['other']={'ID':13530,'Level':1,'detailData':[{'parameterType':'ActiveSkill','params':[1316,-1]}]}
        self.assertEqual(migration.runtime_policy(selected,rows)['speedSources'],[{'vision':14789,'rank':7}])
        for missing in (None,{},dict(rows,duplicate=bartz)):
            with self.assertRaises(ValueError):migration.runtime_policy(selected,missing)
        del rows['lunera']
        with self.assertRaises(ValueError):migration.runtime_policy(selected,rows)
        self.assertIsNone(migration.runtime_policy([],None))

    def runtime(self, setup=''):
        try:from lupa.lua54 import LuaRuntime
        except ImportError:self.skipTest('Lua 5.4 runtime is unavailable')
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute((ROOT/'scripts/fixtures/learned_mr_migration_runtime.lua').read_text())
        controls={'mrRewardMigration':migration.runtime_policy(*self.build_inputs())}
        lua.execute('package.preload.config=function() return '+leader.lua(controls)+' end')
        if setup:lua.execute(setup)
        lua.execute((ROOT/'assets/existing_visions/payload/mr_migration.lua').read_text())
        return lua

    def test_lua_backfills_mastered_rewards_removes_old_speed_and_preserves_other_sources_and_slots(self):
        self.runtime().eval('check_case')('migrate')

    def test_native_parameter_order_is_read_from_reflection(self):
        lua=self.runtime()
        lua.execute('''drain()
            assert(rankCalls[1][1]==1001 and rankCalls[1][2]==13530)
            for _,call in ipairs(rankCalls) do assert(call[2]~=13503) end
            assert(#units[2].raw.passiveSkillIdList==1) -- Crystal Fina MR9, Barusa MR8
        ''')
        self.runtime('reverseArguments=true').eval('check_case')('migrate')
        self.runtime('prefixedArguments=true;levels[1002][13530]=-1').eval('check_case')('migrate')

    def test_bare_id_only_allowed_for_confirmed_native_signature(self):
        for fields in ([['ID']], [['ID'],['ID']], [['UnitId'],['ID']], [['ID'],['VisionId']],
                       [['ID'],['Point']], [['ID','ByteProperty'],['UnitId']],
                       [['ID'],['UnitId','ObjectProperty']], [['ID'],['UnitId'],['Unknown']]):
            with self.subTest(fields=fields):
                lua=self.runtime('customSignature='+leader.lua(fields+[['ReturnValue']]))
                lua.eval('check_case')('failure')
                lua.execute('assert(#rankCalls==0 and probeCount==0 and writeCount==0)')
        for suffix in ([],[['ReturnValue','ByteProperty']],[['ReturnValue'],['ReturnValue']]):
            lua=self.runtime('customSignature='+leader.lua([['ID'],['UnitId']]+suffix))
            lua.eval('check_case')('failure')
            lua.execute('assert(#rankCalls==0 and probeCount==0 and writeCount==0)')

    def test_speed_is_kept_only_for_the_character_with_another_earned_source(self):
        lua=self.runtime('levels[1001][13105]=5;levels[1003][13105]=4')
        lua.execute('''drain()
            assert(table.concat(units[1].raw.passiveSkillIdList,',')=='1316,1333,1009,1364,1346')
            assert(table.concat(units[1].raw.equipSkillList,',')=='1316,1009,-1,1333')
            assert(table.concat(units[3].raw.passiveSkillIdList,',')=='1364')
            assert(units[3].raw.equipSkillList[1]==-1)
            local writes=writeCount
            load();mapHooks[1]();drain();assert(writeCount==writes)
        ''')

    def test_unowned_sources_and_unowned_visions_never_trigger_rank_reads(self):
        lua=self.runtime('saveA.visionList={{ID=13530},{ID=13503}}; levels[1001][13105]=9')
        lua.eval('check_case')('wind-only')
        lua.execute('for _,call in ipairs(rankCalls) do assert(call[2]==13530) end')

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
        lua=self.runtime('failUnit=1003;persistentFailure=true')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount>0 and units[3].raw.equipSkillList[1]==1316)')

    def test_detached_copies_cannot_report_success(self):
        lua=self.runtime('detachedProbe=true')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount==0 and probeCount==1)')
        lua=self.runtime('detach_save_rows()')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount>0 and logs[#logs]:find("did not verify"))')

    def test_broken_native_writer_is_detected_on_transient_data_before_progress_changes(self):
        self.runtime('writerBroken=true').eval('check_case')('failure')

    def test_changed_native_signature_refuses_before_any_progress_change(self):
        self.runtime('signatureBroken=true').eval('check_case')('failure')

    def test_switching_active_saves_during_planning_refuses_all_writes(self):
        self.runtime('changeSaveDuringRank=true').eval('check_case')('failure')

    def test_composed_runtime_is_staged_even_with_other_features_off(self):
        selected,rows=self.build_inputs()
        settings={key:False for key in ('fieldLeader','noEncounters','autoBattle','localMap','evasionStats','practiceBattle')}
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(testing,'settings',return_value=settings):
            root=Path(temporary)
            leader.build(selected,{'ROOT':root,'rows':self.rows.__getitem__,'mr_rows':rows})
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
