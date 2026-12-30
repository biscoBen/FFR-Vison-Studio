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

    def test_startup_loads_and_travel_do_not_access_progress_until_field_input(self):
        lua=self.runtime()
        lua.execute('''
            drain();assert_untouched()
            assert(hooks['/Script/mucha.CPP_BFL_SaveDataUnit:GetMasterPassiveSkillList']==nil)
            assert(#mapPreHooks==1 and #mapHooks==1)
            apply();drain();assert_untouched()
            mapPreHooks[1]();walk();assert_untouched()
            mapHooks[1]();drain();assert_untouched()
            for _=1,10 do move() end
            assert(#queue==1);assert_untouched()
            drain()
            assert(scans>0 and #rankCalls>0 and #ownershipCalls>0 and writeCount>0)
            assert(emptyCount==1,'Only the shrinking learned list should need Empty')
            assert(units[3].raw.passiveSkillIdList[1]==1364)
        ''')

    def test_queued_movement_cannot_cross_a_save_application_or_map_change(self):
        for boundary in ('apply()', 'mapPreHooks[1]();mapHooks[1]()'):
            with self.subTest(boundary=boundary):
                lua=self.runtime()
                lua.execute('move();assert(#queue==1);assert_untouched()')
                lua.execute(boundary)
                lua.execute('drain();assert_untouched();walk();assert(writeCount>0)')

    def test_weak_queue_keeps_cancelled_and_current_callbacks_alive_until_dispatch(self):
        lua=self.runtime("queue=setmetatable({}, {__mode='v'})")
        lua.execute('''
            move();mapPreHooks[1]();mapHooks[1]();move()
            collectgarbage('collect')
            assert(type(queue[1])=='function' and type(queue[2])=='function')
            table.remove(queue,1)()
            assert_untouched()
            collectgarbage('collect')
            assert(type(queue[1])=='function','Stale work released the current callback')
            move();assert(#queue==1)
            drain();assert(writeCount>0)
            assert(next(FFRStudioMRMigration.queued)==nil,'Dispatched callbacks remained rooted')
        ''')

    def test_save_application_suppresses_movement_until_completed(self):
        lua=self.runtime()
        lua.execute('''
            local h=hooks['/Script/mucha.CPP_BFL_SaveData:ApplySaveGameData']
            h[1]();walk();assert_untouched()
            h[2]();drain();assert_untouched()
            walk();assert(writeCount>0)
        ''')

    def test_queued_movement_rechecks_actor_identity_and_playability_before_reading(self):
        for change in ('actor=new_actor()', 'actor.invalid=true', 'actor.flags=0x8000',
                       'actor.flags=0x10000', 'actor.paused=true', 'menu.bIsTransitioning=true'):
            with self.subTest(change=change):
                lua=self.runtime()
                lua.execute('move();assert(#queue==1)')
                lua.execute(change)
                lua.execute('drain();assert_untouched()')
                lua.execute('actor=new_actor();menu.bIsTransitioning=false;walk();assert(writeCount>0)')

    def test_only_a_live_controllable_field_player_triggers_the_first_scan(self):
        lua=self.runtime()
        lua.execute('''
            local function blocked(object,key,value)
                local original=object[key]
                object[key]=value
                walk();assert_untouched()
                object[key]=original
            end
            blocked(actor,'wrongClass',true)
            blocked(actor,'input',false)
            blocked(actor,'paused',true)
            blocked(actor,'m_IsEnableMovement',false)
            blocked(input,'enabled',false)
            blocked(input,'invalid',true)
            blocked(menu,'open',true)
            blocked(menu,'bIsTransitioning',true)
            blocked(menu,'invalid',true)
            blocked(_G,'event',true)
            blocked(_G,'inBattle',true)
            walk();assert(writeCount>0)
        ''')

    def test_destroying_save_and_manager_never_reach_native_rank_lookup(self):
        for target in ('manager','activeSave'):
            with self.subTest(target=target):
                lua=self.runtime(target+'.flags=0x18000')
                lua.execute('walk();assert(#rankCalls==0 and writeCount==0)')

    def test_native_parameter_order_is_read_from_reflection(self):
        lua=self.runtime()
        lua.execute('''walk()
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
                lua.execute('assert(#rankCalls==0 and forbiddenCount==0 and writeCount==0)')
        for suffix in ([],[['ReturnValue','ByteProperty']],[['ReturnValue'],['ReturnValue']]):
            lua=self.runtime('customSignature='+leader.lua([['ID'],['UnitId']]+suffix))
            lua.eval('check_case')('failure')
            lua.execute('assert(#rankCalls==0 and forbiddenCount==0 and writeCount==0)')

    def test_speed_is_kept_only_for_the_character_with_another_earned_source(self):
        lua=self.runtime('levels[1001][13105]=5;levels[1003][13105]=4')
        lua.execute('''walk()
            assert(table.concat(units[1].raw.passiveSkillIdList,',')=='1316,1333,1009,1364,1346')
            assert(table.concat(units[1].raw.equipSkillList,',')=='1316,1009,-1,1333')
            assert(table.concat(units[3].raw.passiveSkillIdList,',')=='1364')
            assert(units[3].raw.equipSkillList[1]==-1)
            local writes=writeCount
            load();mapPreHooks[1]();mapHooks[1]();walk();assert(writeCount==writes)
        ''')

    def test_unowned_sources_and_unowned_visions_never_trigger_rank_reads(self):
        lua=self.runtime('saveA.owned={[13530]=true,[13503]=true}; levels[1001][13105]=9')
        lua.eval('check_case')('wind-only')
        lua.execute('assert(#ownershipCalls>0);for _,call in ipairs(rankCalls) do assert(call[2]==13530) end')
        lua=self.runtime('saveA.owned={}')
        lua.execute('walk();assert(#ownershipCalls>0 and #rankCalls==0 and writeCount==0)')

    def test_unknown_ownership_does_not_grant_or_remove_passives(self):
        for setup in ('unknownOwnership=true', 'ownershipResultType="IntProperty"'):
            with self.subTest(setup=setup):
                lua=self.runtime(setup)
                lua.eval('check_case')('failure')
                lua.execute('assert(#rankCalls==0 and writeCount==0)')

    def test_guest_records_are_not_passed_to_the_party_mastery_getter(self):
        lua=self.runtime("units[5]={UnitId=9999}")
        lua.execute("walk();for _,call in ipairs(rankCalls) do assert(call[1]>=1001 and call[1]<=1008) end;assert(units[5].passiveSkillIdList==nil);assert(units[1].raw.passiveSkillIdList[3]==1364)")

    def test_unavailable_party_members_wait_until_they_have_rejoined_on_a_later_load(self):
        lua=self.runtime()
        lua.execute('''
            units[1].raw.JoinStatus=3
            units[2].raw.JoinStatus=1
            units[3].raw.IsUsable=false
            walk()
            assert(#rankCalls>0)
            for _,call in ipairs(rankCalls) do assert(call[1]==1004) end
            assert(units[1].raw.equipSkillList[1]==1316 and units[3].raw.equipSkillList[1]==1316)
            assert(#units[4].raw.passiveSkillIdList==3)
            units[1].raw.JoinStatus=0
            units[3].raw.IsUsable=true
            load()
            assert(units[1].raw.equipSkillList[1]==-1 and units[3].raw.equipSkillList[1]==-1)
            for _,call in ipairs(rankCalls) do assert(call[1]~=1002) end
        ''')

    def test_map_load_fallback_reconciles_when_native_apply_hook_was_bypassed(self):
        self.runtime().eval('check_case')('map-fallback')

    def test_disabled_or_unselected_other_vision_does_not_authorize_its_save_changes(self):
        self.runtime("require('config').mrRewardMigration.rules[2]=nil").eval('check_case')('wind-only')
        self.runtime("table.remove(require('config').mrRewardMigration.rules,1)").eval('check_case')('earth-only')

    def test_bounds_and_invalid_policy_refuse_all_progress_writes(self):
        # At exactly 2048, backfilling an earned reward would overflow the list.
        for field,size in (('passiveSkillIdList',2050),('equipSkillList',2049),('passiveSkillIdList',2048)):
            with self.subTest(field=field,size=size):
                lua=self.runtime(f'for _=2,{size} do table.insert(units[4].raw.{field},1009) end')
                lua.execute(f'walk();assert(#units[4].raw.{field}=={size})')
                lua.execute('''assert(units[1].raw.passiveSkillIdList[1]==1316)
                    assert(units[1].raw.equipSkillList[1]==1316)
                    assert(logs[#logs]:find('not applied') and writeCount==0)''')
        self.runtime("require('config').mrRewardMigration.rules[1].new=99999").eval('check_case')('failure')

    def test_write_failure_rolls_back_all_units_and_both_arrays(self):
        self.runtime('failUnit=1003').eval('check_case')('failure')
        lua=self.runtime('failUnit=1003;persistentFailure=true')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount>0 and units[3].raw.equipSkillList[1]==1316)')

    def test_detached_copies_cannot_report_success(self):
        lua=self.runtime('detachedRows=true')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount>0 and logs[#logs]:find("did not verify"))')

    def test_ignored_integer_writes_are_detected_by_reading_back_the_save(self):
        lua=self.runtime('writerBroken=true')
        lua.eval('check_case')('failure')
        lua.execute('assert(writeCount>0)')

    def test_changed_native_signature_refuses_before_any_progress_change(self):
        self.runtime('signatureBroken=true').eval('check_case')('failure')

    def test_switching_active_saves_during_planning_refuses_all_writes(self):
        self.runtime('changeSaveDuringRank=true').eval('check_case')('failure')

    def composed_runtime(self, encounters):
        selected,rows=self.build_inputs()
        settings={key:False for key in ('fieldLeader','noEncounters','autoBattle','localMap','evasionStats','practiceBattle')}
        settings['noEncounters']=encounters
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
            if encounters:lua.execute('enable_encounter_fixture()')
            lua.execute('package.preload.config=function() '+payload['files']['Scripts/config.lua']+' end')
            lua.execute(payload['files']['Scripts/main.lua'])
            return lua

    def test_composed_runtime_is_staged_even_with_other_features_off(self):
        self.composed_runtime(False).eval('check_case')('migrate')

    def test_encounter_control_and_migration_share_one_movement_hook(self):
        lua=self.composed_runtime(True)
        lua.execute('''
            local hook=hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove']
            assert(hook[1]==FFRStudioEncounterToggle.move)
            hook[1]({get=function() return actor end})
            assert(FFRStudioEncounterToggle.inputPath~=nil)
            drain();assert_untouched()
        ''')
        lua.eval('check_case')('migrate')


if __name__=='__main__':unittest.main()
