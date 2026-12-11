"""Encounter suppression keeps immediate repair without per-frame effect scans."""
import unittest
import test_no_encounters as encounters


class EncounterPerformanceTests(unittest.TestCase):
    def runtime(self):
        return encounters.NoEncountersTests().lifecycle_runtime()

    def test_fixture_effect_names_resolve_uniquely_when_temporary_addresses_repeat(self):
        lua=self.runtime()
        lua.execute('''
            local original=tostring
            -- Allocators may reuse a discarded temporary table's address.
            tostring=function(value)
                if type(value)=='table' then return 'table: 0xREUSED' end
                return original(value)
            end
            local keep={};local names={}
            for index=1,72 do
                local e=effect(12000,parameters[1001]);keep[index]=e
                local name=e:GetFullName()
                assert(not names[name],'Two live simulated effects share a native name')
                names[name]=true
                local path=name:match('^[^ ]+ (.+)$') or name
                assert(StaticFindObject(path)==e,'Resolve the same live object by its name')
            end
            tostring=original
        ''')

    def test_steady_full_party_walk_does_not_read_foreign_effect_data_or_source_rows(self):
        lua=self.runtime()
        lua.execute('''
            for id=1001,1008 do
                local p=parameters[id] or parameter('Map_Parameter_'..id);parameters[id]=p
                for index=1,8 do p.m_ContEffectList[index]=effect(12000,p) end
            end
            tick();press()
            local creations=effectCreations;local rows=nativeRowReads
            local reads=0;local snapshots={}
            for id,p in pairs(parameters) do
                for index=1,8 do
                    local e=p.m_ContEffectList[index]
                    e.GetEffectData=function() reads=reads+1;error('Unrelated effect data on a steady walk') end
                end
                snapshots[id]=p.m_ContEffectList[9]
            end
            local move=hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]
            for frame=1,120 do
                move({get=function() return actor end})
                if frame%6==0 then tick(.1) end
            end
            assert(reads==0 and nativeRowReads==rows and effectCreations==creations,
                string.format('Steady walk: foreign reads=%d, rows=%d/%d, creations=%d/%d; %s',
                    reads,nativeRowReads,rows,effectCreations,creations,messages[#messages] or ''))
            assert(FFRStudioEncounterToggle.disabled and created==1)
            for id,p in pairs(parameters) do
                assert(p.m_ContEffectList:GetArrayNum()==9 and p.m_ContEffectList[9]==snapshots[id])
                local saved=FFRStudioEncounterToggle.observed[id]
                assert(type(saved.parameterName)=='string' and type(saved.effectName)=='string')
                assert(saved.effect.IsValid==nil and saved.parameter==nil and saved.index==9)
            end
        ''')

    def test_shrunken_array_is_bounds_checked_before_any_cached_index_read(self):
        lua=self.runtime()
        lua.execute('''
            local p=parameters[1001];local foreign=effect(12000,p)
            p.m_ContEffectList[1]=foreign;tick();press()
            local array=p.m_ContEffectList;local meta=getmetatable(array);local index=meta.__index
            meta.__index=function(self,key)
                if type(key)=='number' then
                    assert(key>=1 and key<=self:GetArrayNum(),'Pinned out-of-bounds reads would extend the array')
                end
                return index(self,key)
            end
            array:Empty();array[1]=foreign
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(array:GetArrayNum()==2 and has_effect(p,71000))
            press();assert(array:GetArrayNum()==1 and array[1]==foreign)
        ''')

    def test_same_length_replacement_is_repaired_before_the_next_movement(self):
        lua=self.runtime()
        lua.execute('''
            tick();press();local p=parameters[1001];local array=p.m_ContEffectList
            local foreign=effect(12000,p);array[1]=foreign
            local rows=nativeRowReads;local count=effectCreations
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(effectCreations==count+1 and nativeRowReads==rows+1)
            assert(array:GetArrayNum()==2 and array[1]==foreign and has_effect(p,71000))
            press();assert(array:GetArrayNum()==1 and array[1]==foreign)
        ''')

    def test_reordered_effects_relocate_the_cached_slot_without_duplication(self):
        lua=self.runtime()
        lua.execute('''
            local p=parameters[1001];local foreign=effect(12000,p);p.m_ContEffectList[1]=foreign
            tick();press();local own=p.m_ContEffectList[2]
            p.m_ContEffectList[1]=own;p.m_ContEffectList[2]=foreign
            foreign.GetEffectData=function() error('An existing owned effect already proves suppression') end
            local rows=nativeRowReads;local count=effectCreations
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(nativeRowReads==rows and effectCreations==count)
            assert(FFRStudioEncounterToggle.observed[1001].index==1)
            assert(p.m_ContEffectList:GetArrayNum()==2 and p.m_ContEffectList[1]==own)
            tick();assert(nativeRowReads==rows and effectCreations==count)
        ''')

    def test_external_zero_effect_is_rechecked_when_it_changes_in_place(self):
        lua=self.runtime()
        lua.execute('''
            local p=parameters[1001];local foreign=effect(71000,p);p.m_ContEffectList[1]=foreign
            tick();press();assert(p.m_ContEffectList:GetArrayNum()==1)
            foreign.GetEffectData=function()
                return {ID=12000,EffectType=192,ParamList=returned_params({50})}
            end
            local count=effectCreations
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(effectCreations==count+1 and p.m_ContEffectList:GetArrayNum()==2 and has_effect(p,71000))
            press();assert(p.m_ContEffectList:GetArrayNum()==1 and p.m_ContEffectList[1]==foreign)
        ''')

    def test_one_native_row_lookup_repairs_the_whole_rebuilt_party(self):
        lua=self.runtime()
        lua.execute('''
            for id=1003,1008 do parameters[id]=parameter('Map_Parameter_'..id) end
            tick();press();local rows=nativeRowReads;local count=effectCreations
            for _,p in pairs(parameters) do p.m_ContEffectList:Empty() end
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(nativeRowReads==rows+1 and effectCreations==count+8)
            for _,p in pairs(parameters) do assert(has_effect(p,71000)) end
        ''')

    def test_context_boundaries_clear_cached_identities_and_resume_safely(self):
        lua=self.runtime()
        lua.execute('''
            tick();press();local runtime=FFRStudioEncounterToggle
            assert(next(runtime.observed))
            for _,flag in ipairs({'menuOpen','event','inBattle'}) do
                _G[flag]=true;tick();assert(next(runtime.observed)==nil)
                _G[flag]=false;tick();assert(next(runtime.observed))
            end
            hooks['/Script/mucha.CPP_MapTransitionTrigger:ExecuteTransition'][1]()
            assert(next(runtime.observed)==nil);tick();assert(next(runtime.observed))
            press();assert(next(runtime.observed)==nil and not runtime.disabled)
        ''')

    def test_retiring_cached_effect_is_rejected_before_reading_its_name_or_data(self):
        lua=self.runtime()
        lua.execute('''
            tick();press();local own=parameters[1001].m_ContEffectList[1]
            own.flags=0x8000
            own.GetFullName=function() error('Retiring effect name') end
            own.GetEffectData=function() error('Retiring effect data') end
            hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]({get=function() return actor end})
            assert(next(FFRStudioEncounterToggle.observed)==nil)
            parameters[1001].m_ContEffectList:Empty();tick()
            assert(has_effect(parameters[1001],71000))
        ''')


if __name__=='__main__':unittest.main()
