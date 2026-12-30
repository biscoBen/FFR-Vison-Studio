"""Real native definitions and executable UE4SS ownership/lifecycle contracts."""
import copy
import json
from pathlib import Path
import unittest

from test_sephira_runtime_rewards import inputs
import _ffr_esper_mastery as esper
import _ffr_sephira as pack
from sephira_esper_kits import revise,REWARDS

ROOT=Path(__file__).resolve().parents[1]


class EsperMasteryTests(unittest.TestCase):
    def command_runtime(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute('cmd=install_command_fixture()')
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        return lua

    def test_shiva_spawn_identifies_fina_without_execute_and_pays_each_action_once(self):
        lua=self.command_runtime()
        lua.execute('''
            -- Both Finas are present. Only Fina has the four mastery bonuses.
            fina.parameter.passives={1960,1961,1962,1963}
            fina.parameter.effects={[196000]=true,[196100]=true,[196200]=true,[196300]=true}
            fina.parameter.count=1;fina.parameter.maxmp=788;fina.parameter.mp=242
            tick()
            cmd.queue(cmd.action(2,431000));fina.parameter.mp=192
            for _=1,16 do tick() end
            assert(next(FFRStudioEsperMastery.summoners)==nil and cmd.lookups==0)
            local shiva=actor(10453,'Shiva');shiva.ai.m_SkillId=-1
            actors={fina,archmage,shiva}
            tick()
            assert(shiva.parameter.maxhp==120 and shiva.parameter.hp==120)
            assert(fina.parameter.mp==192 and archmage.parameter.mp==10)
            shiva.parameter.hp=75;shiva.wrappers=true
            for _=1,8 do tick() end
            assert(shiva.parameter.hp==75 and shiva.ai.effectCalls[196001]==1)
            assert(shiva.ai.effectCalls[196201]==1 and shiva.ai.effectCalls[196202]==1)
            assert(cmd.lookups==1 and cmd.signatureReads==1)
            shiva.parameter.count=1
            cmd.finish(shiva,300350);cmd.finish(shiva,300350)
            assert(fina.parameter.mp==215)
            cmd.queue();fina.parameter.count=2;tick()
            cmd.queue(cmd.action(3,408010));tick()
            shiva.parameter.count=2;shiva.ai.remaining=0
            assert(shiva.ai:GetRemainingActionNumSummonedUnit()==1)
            assert(shiva.ai:GetRemainingActionNumSummonedUnit()==1)
            cmd.finish(shiva,220070);assert(fina.parameter.mp==238)
            local previous=math.random;math.random=function() return 30 end
            shiva.ai:SetSkill(220070)
            assert(shiva.ai.skill==300040,'The confirmed caster supplies the early special bonus')
            math.random=previous
            shiva.parameter.count=3
            assert(shiva.ai:GetRemainingActionNumSummonedUnit()==0)
            cmd.finish(shiva,300040,-1);cmd.finish(shiva,300040,-1)
            assert(fina.parameter.mp==261 and fina.ai.effectCalls[196101]==3)
            assert(archmage.parameter.mp==10 and not archmage.ai.effectCalls[196101])
            assert(next(FFRStudioEsperMastery.errors)==nil)
        ''')

    def test_confirmed_archmage_uses_her_own_vision_and_never_borrows_finas_rewards(self):
        lua=self.command_runtime()
        lua.execute('''
            fina.parameter.passives={1960,1963}
            archmage.parameter.m_pVision=actor(13515,'Eiko')
            archmage.parameter.m_pVision.parameter.passives={1961,1962}
            cmd.queue(cmd.action(2,431000),cmd.action(3,430990))
            local ifrit=actor(10452,'Ifrit')
            actors={fina,archmage,ifrit};tick()
            assert(ifrit.parameter.maxhp==120 and not ifrit.ai.effectCalls[196001])
            cmd.queue(cmd.action(2,430990));tick()
            ifrit.parameter.count=1;cmd.finish(ifrit,414010)
            assert(archmage.parameter.mp==13 and fina.parameter.mp==10)
            assert(FFRStudioEsperMastery.states.Ifrit.caster==archmage)
            assert(next(FFRStudioEsperMastery.errors)==nil)
        ''')

    def test_unmarked_caster_does_not_inherit_mastery_from_party_member(self):
        for other in ('{}','{1960,1961,1962,1963}'):
            with self.subTest(other=other):
                lua=self.command_runtime()
                lua.execute('archmage.parameter.passives='+other)
                lua.execute('''
                    cmd.queue(cmd.action(2,431000))
                    local shiva=actor(10453,'Shiva')
                    actors={fina,archmage,shiva};tick()
                    shiva.parameter.count=1;cmd.finish(shiva,300350)
                    assert(next(shiva.ai.effectCalls)==nil)
                    assert(fina.parameter.mp==10 and archmage.parameter.mp==10)
                    assert(next(FFRStudioEsperMastery.errors)==nil)
                ''')

    def test_canceled_ambiguous_and_unrelated_commands_cannot_claim_a_spawn(self):
        for case,commands in {
            'cancel':'cmd.queue(cmd.action(2,431000));tick();cmd.queue()',
            'item':'cmd.queue(cmd.action(2,431000,true))',
            'wrong esper':'cmd.queue(cmd.action(2,430990))',
            'other caster':'cmd.queue(cmd.action(0,431000))',
            'both casters':'cmd.queue(cmd.action(2,431000),cmd.action(3,431000))',
            'already acted':'shiva.parameter.count=1;cmd.queue(cmd.action(2,431000))',
            'wrong signature':"cmd.returnKind='BoolProperty';cmd.queue(cmd.action(2,431000))",
        }.items():
            with self.subTest(case=case):
                lua=self.command_runtime()
                lua.execute('''
                    fina.parameter.passives={1960,1961,1962}
                    archmage.parameter.passives={1960,1961,1962}
                    shiva=actor(10453,'Shiva')
                ''')
                lua.execute(commands)
                lua.execute('''
                    actors={fina,archmage,shiva};tick()
                    assert(next(shiva.ai.effectCalls)==nil)
                    cmd.queue(cmd.action(2,431000));tick()
                    shiva.parameter.count=1;cmd.finish(shiva,300350)
                    assert(next(shiva.ai.effectCalls)==nil,'A later command cannot claim an older esper')
                    assert(fina.parameter.mp==10 and archmage.parameter.mp==10)
                ''')
                if case=='wrong signature': self.assertEqual(lua.eval('cmd.lookups'),0)
                else: self.assertTrue(lua.eval('next(FFRStudioEsperMastery.errors)==nil'))

    def test_confirmed_cast_is_consumed_once_then_resets_for_another_cast_or_battle(self):
        lua=self.command_runtime()
        lua.execute('''
            fina.parameter.passives={1960};archmage.parameter.passives={1962}
            local function spawn()
                local shiva=actor(10453,'Shiva')
                actors={fina,archmage,shiva};tick()
                return shiva
            end
            cmd.queue(cmd.action(2,431000))
            local first=spawn()
            assert(first.ai.effectCalls[196001]==1)
            local duplicate=spawn()
            assert(next(duplicate.ai.effectCalls)==nil,'A lingering command must not be consumed twice')
            fina.parameter.count=1
            local second=spawn()
            assert(second.ai.effectCalls[196001]==1)
            cmd.queue(cmd.action(3,431000));tick()
            local third=spawn()
            assert(second.parameter.maxhp==100 and third.parameter.maxhp==120)
            assert(not third.ai.effectCalls[196001])
            battleUI.bDuringBattle=false;tick()
            assert(next(FFRStudioEsperMastery.states)==nil)
            battleUI.bDuringBattle=true
            local fresh=spawn()
            assert(fresh.parameter.maxhp==120,'The same caster and action count may recur next battle')
            assert(next(FFRStudioEsperMastery.errors)==nil)
        ''')

    def test_rejected_command_cannot_fall_back_to_the_only_fina_on_later_scans_or_hooks(self):
        for commands,hook_first in (
            ('cmd.action(0,431000)',False),
            ('cmd.action(0,431000),cmd.action(2,431000)',False),
            ('cmd.action(0,431000)',True),
        ):
            with self.subTest(commands=commands,hook_first=hook_first):
                lua=self.command_runtime()
                lua.globals().hookFirst=hook_first
                lua.execute('cmd.queue('+commands+')')
                lua.execute('''
                    partyActors={[1003]=fina}
                    fina.parameter.passives={1960,1961,1962,1963}
                    local shiva=actor(10453,'Shiva')
                    actors={fina,shiva}
                    if hookFirst then assert(shiva.ai:GetRemainingActionNumSummonedUnit()==2) end
                    tick()
                    cmd.queue()
                    for _=1,6 do
                        tick()
                        assert(shiva.ai:GetRemainingActionNumSummonedUnit()==2)
                        shiva.parameter.think=2;assert(shiva.parameter:GetThinkNum()==2)
                        shiva.ai.remaining=0
                        assert(shiva.ai:GetRemainingActionNumSummonedUnit()==0)
                        shiva.ai.remaining=2
                    end
                    shiva.parameter.count=1;cmd.finish(shiva,300350)
                    assert(fina.parameter.mp==10 and next(shiva.ai.effectCalls)==nil)
                    actors={fina};tick()
                    local later=actor(10453,'Shiva')
                    actors={fina,later};tick()
                    assert(later.parameter.maxhp==120,'A rejection belongs to the old spawn only')
                    assert(next(FFRStudioEsperMastery.errors)==nil)
                ''')

    def test_execute_conflict_requires_explicit_owner_and_agreement_keeps_native_owner(self):
        lua=self.command_runtime()
        lua.execute('''
            fina.parameter.passives={1960,1961};archmage.parameter.passives={1962}
            fina.ai:SetSkill(431000);fina.ai:Execute()
            cmd.queue(cmd.action(3,431000))
            local shiva=actor(10453,'Shiva')
            actors={fina,archmage,shiva}
            assert(shiva.ai:GetRemainingActionNumSummonedUnit()==2)
            tick()
            cmd.queue();tick()
            assert(next(shiva.ai.effectCalls)==nil)
            shiva.parameter.m_pVisionOwner=archmage;tick()
            assert(shiva.parameter.maxhp==120 and not shiva.ai.effectCalls[196001])
            fina.ai:SetSkill(430990);fina.ai:Execute()
            cmd.queue(cmd.action(2,430990))
            local ifrit=actor(10452,'Ifrit')
            actors={fina,archmage,ifrit};tick()
            assert(ifrit.ai.effectCalls[196001]==1 and ifrit.parameter.maxhp==100)
            assert(next(FFRStudioEsperMastery.errors)==nil)
        ''')

    def test_optional_owner_hook_failure_does_not_disable_mastery_for_a_sole_summoner(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute('''
            local register=RegisterHook
            function RegisterHook(path,pre,post)
                if path=='/Script/mucha.CPP_BtlUnitAI:Execute' then error('Unavailable owner hook fixture') end
                register(path,pre,post)
            end
            fina=actor(1006,'ArchmageFina');partyActors={[1006]=fina}
            fina.parameter.passives={1960,1961,1962,1963}
        ''')
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            assert(FFRStudioEsperMastery.errors['summoner action hook'])
            assert(hooks['/Script/mucha.CPP_BtlUnitAI:SetSkill'])
            local summon=actor(10452,'Ifrit');actors={fina,summon};tick()
            assert(summon.parameter.maxhp==120 and summon.ai.effectCalls[196001]==1)
            summon.parameter.count=2;summon.ai.remaining=0
            assert(summon.ai:GetRemainingActionNumSummonedUnit()==1)
        ''')

    def test_archmage_fina_preserves_all_rewards_spirit_vision_and_lifecycle_contracts(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute("fina=actor(1006,'ArchmageFina');partyActors={[1006]=fina}")
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.globals().run_tests()
        lua.globals().run_reader_failure_tests()

    def test_both_finas_use_executing_summoner_without_transferring_existing_espers(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            local archmage=actor(1006,'ArchmageFina')
            partyActors={[1003]=fina,[1006]=archmage}
            fina.parameter.passives={1960}
            archmage.parameter.passives={1961,1962,1963}
            fina.ai:SetSkill(430990);archmage.ai:SetSkill(430990)
            assert(next(FFRStudioEsperMastery.summoners)==nil,'Queued choices are not executed summons')
            local first=actor(10452,'FirstIfrit');actors={fina,archmage,first};tick()
            assert(next(first.ai.effectCalls)==nil,'Never borrow one candidate caster based on their rewards')
            archmage.ai:Execute();tick()
            assert(first.parameter.maxhp==120 and first.ai.effectCalls[196001]==nil)
            first.parameter.count=2;first.ai.remaining=0
            assert(first.ai:GetRemainingActionNumSummonedUnit()==1)
            fina.ai:Execute();tick()
            assert(FFRStudioEsperMastery.states.FirstIfrit.caster==archmage,'A later cast must not transfer an existing esper')
            local second=actor(10452,'SecondIfrit');actors={fina,archmage,first,second};tick()
            assert(second.parameter.maxhp==100 and second.ai.effectCalls[196001]==1)
            first.parameter.count=3;first.ai.m_SkillId=300020
            local job={IsValid=function() return true end,HasAnyFlags=function() return false end,
                       m_pActionUnit=first,m_pSkill=first}
            hooks['/Script/mucha.CPP_BtlJobSkill:OnFinishedSkillSequence'][2]({get=function() return job end})
            assert(archmage.parameter.mp==13 and fina.parameter.mp==10,'Recover MP only for the actual summoner')
            local random=math.random;math.random=function() return 30 end
            first.ai.remaining=1;first.ai:GetRemainingActionNumSummonedUnit();first.ai:SetSkill(414010)
            assert(first.ai.skill==300020,'Archmage retains the 30% special proc')
            first.parameter.count=4;math.random=function() return 31 end;first.ai:SetSkill(414010)
            assert(first.ai.skill==414010,'Roll 31 must not proc')
            first.parameter.count=5;first.ai.remaining=0;first.ai:GetRemainingActionNumSummonedUnit()
            math.random=function() error('Never reroll the final special') end
            first.ai:SetSkill(300020);assert(first.ai.skill==300020);math.random=random
        ''')

    def test_explicit_archmage_owner_and_unsupported_casters_do_not_borrow_other_rewards(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            local archmage=actor(1006,'ArchmageFina')
            partyActors={[1003]=fina,[1006]=archmage}
            fina.parameter.passives={1960};archmage.parameter.passives={1962}
            fina.ai:SetSkill(430990);fina.ai:Execute()
            local linked=actor(10452,'LinkedIfrit');linked.parameter.m_pVisionOwner=archmage
            actors={fina,archmage,linked};tick()
            assert(linked.parameter.maxhp==120 and linked.ai.effectCalls[196001]==nil)
            local enemyOwner=actor(1006,'EnemyArchmage');enemyOwner.parameter.relation=2
            local rejected=actor(10452,'EnemyOwnedIfrit');rejected.parameter.m_pVisionOwner=enemyOwner
            actors={fina,archmage,linked,rejected};tick();assert(next(rejected.ai.effectCalls)==nil)
            local rain=actor(1001);rain.ai:SetSkill(430990);rain.ai:Execute()
            partyActors={[1006]=archmage}
            local unsupported=actor(10452,'UnsupportedCaster');actors={archmage,unsupported};tick()
            assert(next(unsupported.ai.effectCalls)==nil,'An unsupported summon must not inherit Archmage bonuses')
            battleUI.bDuringBattle=false;tick()
            assert(next(FFRStudioEsperMastery.summoners)==nil and next(FFRStudioEsperMastery.states)==nil)
            battleUI.bDuringBattle=true
            local fresh=actor(10452,'FreshBattle');actors={archmage,fresh};tick()
            assert(fresh.parameter.maxhp==120,'A sole native Archmage is recognized without a captured cast')
        ''')

    def test_captured_native_party_commands_and_nine_summon_targets_match_owner_tracking(self):
        from lupa.lua54 import LuaRuntime
        native=json.loads((ROOT/'scripts/fixtures/esper_summoners_native.json').read_bytes())
        self.assertEqual([u['ID'] for u in native['summoners']],[1003,1006])
        self.assertTrue(all(any(c['SkillId']==6 for c in u['detailData']) for u in native['summoners']))
        self.assertEqual(len(native['summons']),9)
        self.assertEqual(native['executionHook']['path'],'/Script/mucha.CPP_BtlUnitAI.Execute')
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute("archmage=actor(1006,'ArchmageFina');partyActors={[1006]=archmage}")
        for row in native['summons']:
            lua.execute(f"archmage.ai:SetSkill({row['skillId']});archmage.ai:Execute();assert(FFRStudioEsperMastery.summoners[{row['unitId']}].actor==archmage)")

    def test_revelry_proc_is_thirty_of_a_hundred_rolls_with_one_roll_per_action_and_native_finale(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            fina.parameter.passives={1963}
            local summon=actor(10452,'Ifrit');actors={fina,summon};tick()
            summon.ai.remaining=2;summon.ai:GetRemainingActionNumSummonedUnit()
            local random=math.random;local calls,specials=0,0
            for roll=1,100 do
                summon.parameter.count=roll
                math.random=function(low,high) assert(low==1 and high==100);calls=calls+1;return roll end
                summon.ai:SetSkill(414010)
                assert((summon.ai.skill==300020)==(roll<=30),'Only rolls 1 through 30 proc')
                if summon.ai.skill==300020 then specials=specials+1 end
                summon.ai:SetSkill(500020);summon.ai:SetSkillRandom(0)
                assert(calls==roll,'Repeated native selection callbacks must not reroll this action')
            end
            assert(specials==30 and calls==100)
            summon.ai.remaining=0;summon.ai:GetRemainingActionNumSummonedUnit()
            summon.parameter.count=101;math.random=function() error('Never roll the native final special') end
            summon.ai:SetSkill(300020);assert(summon.ai.skill==300020)
            assert(calls==100);math.random=random
        ''')

    def test_rikku_pharmacology_updates_only_mr7_and_preserves_later_edits(self):
        from sephira_rikku_pharmacology import revise as revise_rikku
        catalog,_,_=inputs()
        p=next(p for p in catalog['presets'] if p['id']=='rikku')
        unit=copy.deepcopy(p['pharmacologyKitBefore'])
        unit['sephiraVision']={'version':1,'preset':'rikku','enabled':False}
        unit['awakening'][0].reverse()
        unit['sephiraPassiveText']={'1387':{'name':'My label','desc':'My text'}}
        unit['en']='My Rikku';unit['stats']['Attack']=999
        before=copy.deepcopy(unit)
        esper.repair(unit)
        self.assertEqual(unit['synchro'][7],[['PassiveSkill',1044,-1]])
        for key in before.keys()-{'synchro','sephiraKitRevision'}:
            self.assertEqual(unit[key],before[key],key)
        for rank in set(range(10))-{7}:self.assertEqual(unit['synchro'][rank],before['synchro'][rank])
        self.assertEqual(unit['master']['id'],1352700)
        unit['synchro'][7]=[['PassiveSkill',1280,-1]]
        later=copy.deepcopy(unit);esper.repair(unit);self.assertEqual(unit,later)
        conflict=copy.deepcopy(before);conflict['synchro'][7]=[['PassiveSkill',1280,-1]]
        original=copy.deepcopy(conflict)
        with self.assertRaisesRegex(ValueError,'MR7 was edited'):esper.repair(conflict)
        self.assertEqual(conflict,original)
        self.assertEqual(revise_rikku(copy.deepcopy(catalog)),catalog)

    def test_eiko_support_update_migrates_current_kit_without_touching_mastery(self):
        catalog,_,_=inputs()
        p=next(p for p in catalog['presets'] if p['id']=='eiko')
        unit=copy.deepcopy(p['profile'])
        unit['sephiraVision']={'version':1,'preset':'eiko','enabled':True}
        raise_grant=['ActiveSkill',210140,-1]
        shellga=['ActiveSkill',230070,-1]
        unit['awakening'][0].remove(raise_grant)
        unit['awakening'][1].remove(shellga)
        unit['awakening'][1].insert(1,raise_grant)
        unit['sephiraKitRevision']=1
        unit['awakening'][0].append(['ActiveSkill',210120,-1])
        before=copy.deepcopy(unit)
        esper.repair(unit)
        self.assertIn(raise_grant,unit['awakening'][0])
        self.assertNotIn(raise_grant,unit['awakening'][1])
        self.assertIn(shellga,unit['awakening'][1])
        self.assertIn(['ActiveSkill',210120,-1],unit['awakening'][0])
        for field in before.keys()-{'awakening','sephiraKitRevision'}:
            self.assertEqual(unit[field],before[field],field)
        self.assertTrue(all(len(t)<=8 for t in unit['awakening']))
        fixed=copy.deepcopy(unit);esper.repair(unit);self.assertEqual(unit,fixed)

    def test_mystea_swaps_keep_master_and_ap_at_rank_nine(self):
        catalog,_,_=inputs();p=next(p for p in catalog['presets'] if p['id']=='mystea')
        unit=copy.deepcopy(p['esperKitBefore']);before=copy.deepcopy(unit)
        unit['sephiraVision']={'version':1,'preset':'mystea','enabled':True}
        esper.repair(unit)
        self.assertEqual(unit['synchro'],p['profile']['synchro'])
        for a,b in ((2,2),(5,9),(9,5)):self.assertEqual(unit['synchro'][a][0],before['synchro'][b][0])
        self.assertEqual(unit['synchro'][9][1:],before['synchro'][9][1:])
        self.assertEqual(unit['awakening'],before['awakening'])
    def test_reviewed_rewards_no_summons_and_native_healing_operations(self):
        catalog,rows,units=inputs()
        by={p['id']:p for p in catalog['presets']}
        for name,rewards in REWARDS.items():
            u=by[name]['profile']
            self.assertEqual([u['synchro'][r][0][:2] for r in (1,3,5,7,9)],[list(g) for g in rewards])
            self.assertEqual([len(t) for t in u['synchro']],[0,1,1,1,1,1,1,1,1,3])
            self.assertEqual(u['id'],by[name]['esperKitBefore']['id'])
        eiko=by['eiko']['profile']
        learned={g[1] for tier in eiko['awakening'] for g in tier if g[0]=='ActiveSkill'}
        self.assertTrue({430990,431000}.isdisjoint(learned))
        self.assertIn(['PassiveSkill',1045,-1],eiko['awakening'][2])
        self.assertIn(['PassiveSkill',1256,-1],eiko['awakening'][3])
        result=pack.player_units([dict(eiko,sephiraVision={'version':1,'preset':'eiko','enabled':True})],rows.__getitem__)[0]
        heal=result['skills']['486545'];regen=result['skills']['486548']
        self.assertEqual(heal['from'],215000)
        self.assertEqual(heal['set']['availableLocation'],'Anywhere')
        self.assertEqual(regen['from'],210050)
        self.assertEqual(regen['set']['TargetType'],'Group')
        self.assertEqual(regen['visuals'],210050)

    def test_backend_kit_migration_is_atomic_idempotent_and_keeps_private_edits(self):
        catalog,rows,_=inputs()
        for p in catalog['presets']:
            if p['id'] not in REWARDS:continue
            unit=copy.deepcopy(p['esperKitBefore']);unit['sephiraVision']={'version':1,'preset':p['id'],'enabled':False}
            unit['en']='My name';unit['stats']['Mind']=999
            unit['studioAcquisition']={'version':1,'location':'mitra_shop','random':False,'hideSpoilers':False}
            original=copy.deepcopy(unit)
            esper.repair(unit)
            for key in ('id','key','en','stats','ffbe','lb_custom','studioAcquisition','sephiraVision'):
                self.assertEqual(unit[key],original[key])
            self.assertEqual(unit['awakening'],p['profile']['awakening'])
            self.assertEqual(unit['synchro'],p['profile']['synchro'])
            before=copy.deepcopy(unit);esper.repair(unit);self.assertEqual(unit,before)
            edited=copy.deepcopy(original);edited['synchro'][7][0][1]=9999
            before=copy.deepcopy(edited)
            with self.assertRaisesRegex(ValueError,'MR7 was edited'):esper.repair(edited)
            self.assertEqual(edited,before)
        self.assertEqual(revise(copy.deepcopy(catalog)),catalog)

    def test_native_effect_definitions_are_private_non_recurring_and_equippable(self):
        _,rows,units=inputs();before=copy.deepcopy(rows);tables={}
        esper.prepare(tables,rows.__getitem__,units)
        self.assertEqual(rows,before)
        from _ffr_testing import apply_fields
        passives=tables[esper.PASSIVE]['add']
        fx={op['set']['ID']:apply_fields(rows[esper.EFFECT][op['cloneFrom']],op['set']) for op in tables[esper.EFFECT]['add']}
        self.assertLessEqual(set(esper.IDS),{p['set']['ID'] for p in passives})
        retired={pack.private_passive_id(p['preset'],p['source']) for p in esper.data()['retiredPassives']}
        self.assertEqual({p['set']['ID'] for p in passives},set(esper.IDS)|retired)
        self.assertEqual(len(fx),8)
        for p in passives:
            self.assertTrue(1000<=p['set']['ID']<2000)
            self.assertGreater(p['set']['equipCost'],0)
            if p['set']['ID'] in esper.IDS:
                self.assertEqual(p['set']['effectBundleList'][0]['passiveSkillAddTiming'],'SpawnUnit')
        self.assertEqual(fx[196001]['ParamList'][0],20)
        self.assertEqual(fx[196201]['ParamList'][0],20)
        self.assertEqual(fx[196101]['ParamList'][:3],[3,2,2])
        self.assertEqual(fx[196101]['applyTiming'],'AddEffect')
        self.assertEqual(fx[196101]['proceedTiming'],'AddEffect')
        self.assertEqual(fx[196101]['effectEndActionNum'],1)
        self.assertEqual(fx[196202]['ParamList'][:3],[20,1,2])
        cat=esper.catalog({'passives':[]})
        self.assertEqual(len(cat['passives']),4)
        with self.assertRaisesRegex(ValueError,'overlaps'):esper.catalog(cat)

    def test_native_game_thread_loop_preserves_all_mastery_contracts_without_async_entry(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute('''
            nativeCallback=setmetatable({}, {__mode='v'})
            function LoopInGameThreadWithDelay(ms,fn)
                assert(ms==200);nativeCallback[1]=fn;tick=fn;return 71
            end
            function LoopAsync() error('No background Lua entry with the native scheduler') end
            function ExecuteInGameThread() error('No per-tick queue with the native scheduler') end
        ''')
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            collectgarbage('collect')
            assert(type(nativeCallback[1])=='function' and nativeCallback[1]()==false)
            assert(FFRStudioEsperMastery.loopHandle==71)
        ''')
        lua.globals().run_tests()
        lua.globals().run_reader_failure_tests()

    def test_failed_native_registration_uses_a_rooted_bounded_retry_bridge(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute('''
            function LoopInGameThreadWithDelay() error('unavailable native loop') end
            waiting=setmetatable({}, {__mode='v'});queued=0
            function ExecuteInGameThread(fn) queued=queued+1;waiting[1]=fn end
        ''')
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            tick();local first=waiting[1]
            for _=1,19 do tick() end
            assert(queued==1)
            tick();assert(queued==2 and waiting[1]==first)
            first=nil;collectgarbage('collect')
            assert(type(waiting[1])=='function')
            waiting[1]();assert(FFRStudioEsperMastery.pending==nil)
            tick();assert(queued==3)
        ''')

    def test_runtime_lifecycle_ownership_and_finale_contracts(self):
        try:from lupa import LuaRuntime
        except ImportError:self.skipTest('lupa is needed for executable Lua checks')
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.globals().run_tests()
        lua.globals().run_reader_failure_tests()

    def test_spawn_scan_skips_worlds_and_destroying_actors_without_dereferencing_them(self):
        from lupa.lua54 import LuaRuntime
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute((ROOT/'assets/existing_visions/payload/esper_mastery.lua').read_text())
        lua.execute('''
            local original=FindAllOf;local reads=0
            local old=actor(10451)
            old.flags=0x8000
            old.GetFullName=function() reads=reads+1;error('destroying actor name') end
            old.GetUnitAI=function() reads=reads+1;error('destroying actor AI') end
            actors={old}
            tick();assert(reads==0)
            battleUI.bDuringBattle=false
            FindAllOf=function(class)
                assert(class=='CPP_UI_BattleSubsystem','No spawn scan outside battle')
                return original(class)
            end
            for _=1,120 do tick();collectgarbage('collect') end
            assert(next(FFRStudioEsperMastery.states)==nil)
            FindAllOf=original;battleUI.bDuringBattle=true
            actors={actor(10451)};tick()
            assert(FFRStudioEsperMastery.states.Actor10451~=nil)
        ''')

    def test_returned_capture_contract_rejects_old_unwrapped_and_no_argument_reads(self):
        try:from lupa.lua54 import LuaRuntime
        except ImportError:self.skipTest('lupa is needed for executable Lua checks')
        lua=LuaRuntime()
        lua.execute((ROOT/'scripts/fixtures/esper_mastery_runtime.lua').read_text())
        lua.execute('''
            fina.parameter.effects[196000]=true
            local list=fina.parameter:GetContEffectList()
            assert(type(list)=='table' and type(list[1].get)=='function')
            local ok,error=pcall(function() return list[1]:IsValid() end)
            assert(not ok and error:find('IsValid',1,true))
            ok,error=pcall(function() return fina.parameter:GetPassiveSkillList() end)
            assert(not ok and error:find('expected 1 parameters',1,true))
            fina.parameter.passives={1960,1961,1962,1963}
            local out={};fina.parameter:GetPassiveSkillList(out)
            assert(#out==4 and out[1]:get()==1960)
        ''')


if __name__=='__main__':unittest.main()
