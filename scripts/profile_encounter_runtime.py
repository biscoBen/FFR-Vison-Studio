"""Count Lua/native calls in a repeatable two-second walk, not actual game FPS."""
from pathlib import Path
import argparse,json,subprocess
from lupa.lua54 import LuaRuntime

repo=Path(__file__).resolve().parents[1]
root=repo/'scripts/fixtures'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--baseline-ref',help='Compare an older committed runtime, e.g. 7f35e9d')
args=parser.parse_args()
relative='assets/existing_visions/payload/encounter_toggle.lua'
code=(subprocess.check_output(['git','show',args.baseline_ref+':'+relative],cwd=repo).decode()
      if args.baseline_ref else (repo/relative).read_text())

def scenario(disabled,party=2,foreign=0):
    lua=LuaRuntime()
    def value(v):
        if isinstance(v,dict):return lua.table_from({k:value(x) for k,x in v.items()})
        if isinstance(v,list):return lua.table_from([value(x) for x in v])
        return v
    lua.execute((root/'encounter_toggle_runtime.lua').read_text())
    lua.globals().nativeSource=value(json.loads((root/'encounter_control_native.json').read_bytes()))
    lua.execute('local create_status_hud=(function()\n'+(repo/'assets/existing_visions/payload/status_hud.lua').read_text()+'\nend)();\n'+code)
    lua.globals().partyCount=party;lua.globals().foreignCount=foreign
    lua.execute('''
        for id=1003,1000+partyCount do parameters[id]=parameter('Map_Parameter_'..id) end
        calls={objects=0,parameters=0,contexts=0,tables=0,foreignEffects=0}
        local lookup=StaticFindObject
        local map=lookup('/Script/mucha.Default__CPP_BFL_Map')
        local systems=lookup('/Script/Engine.Default__SubsystemBlueprintLibrary')
        local input=systems:GetWorldSubsystem(actor,classes['mucha.CPP_InputManager'])
        local parameterLookup=map.GetMapUnitParameter
        map.GetMapUnitParameter=function(self,id)
            calls.parameters=calls.parameters+1;return parameterLookup(self,id)
        end
        local contexts=input.GetAllIMCStackList
        input.GetAllIMCStackList=function(self)
            calls.contexts=calls.contexts+1;return contexts(self)
        end
        local tables=input.GetDataTable
        input.GetDataTable=function(self,kind)
            calls.tables=calls.tables+1;return tables(self,kind)
        end
        StaticFindObject=function(path)
            calls.objects=calls.objects+1;return lookup(path)
        end
        for _,p in pairs(parameters) do
            for index=1,foreignCount do
                local e=effect(12000,p);local data=e.GetEffectData
                e.GetEffectData=function(self)
                    calls.foreignEffects=calls.foreignEffects+1;return data(self)
                end
                p.m_ContEffectList[index]=e
            end
        end
        tick()
    ''')
    if disabled:lua.execute('press()')
    lua.execute('''
        local move=hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove'][1]
        local owner={get=function() return actor end}
        -- Prime the same input-owner path in both conditions.
        move(owner)
        for key in pairs(calls) do calls[key]=0 end
        local createdBefore=effectCreations or 0
        local rowsBefore=nativeRowReads or 0
        for frame=1,120 do
            clock=clock+1/60
            move(owner)
            if frame%6==0 then FFRStudioEncounterToggle.tick() end
        end
        calls.rows=(nativeRowReads or 0)-rowsBefore
        calls.created=(effectCreations or 0)-createdBefore
        assert(FFRStudioEncounterToggle.disabled==''' + ('true' if disabled else 'false') + ''')
    ''')
    return {'encounters':'OFF' if disabled else 'ON','party':party,'foreign_effects_each':foreign,
            'simulated_seconds':2,'movement_callbacks':120,'timer_ticks':20,
            'native_calls':dict(lua.globals().calls)}

results=[scenario(False),scenario(True),scenario(True,8,8)]
print(json.dumps(results,indent=2))
