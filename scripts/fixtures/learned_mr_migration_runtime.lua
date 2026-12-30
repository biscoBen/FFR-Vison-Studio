-- Synthetic native reflection/struct semantics; never a real save.
local function copy(t)
    if type(t)~='table' then return t end
    local n={};for k,v in pairs(t) do n[k]=copy(v) end;return n
end
local function same(a,b)
    if #a~=#b then return false end
    for i,v in ipairs(a) do if b[i]~=v then return false end end
    return true
end
local function ref(value) return {get=function() return value end} end
local function array(raw)
    return setmetatable({ForEach=function(_,visit)
        for i,v in ipairs(raw) do visit(i-1,ref(v)) end
    end},{__len=function() return #raw end})
end
failUnit=nil;writerBroken=false;probeCount=0;signatureBroken=false;reverseArguments=false;prefixedArguments=false
writeCount=0;logs={};hooks={};queue={};rankCalls={};mapHooks={};changeSaveDuringRank=false
local function unit(fields,active)
    return setmetatable({}, {__index=function(_,key)
        if key=='passiveSkillIdList' or key=='equipSkillList' then return array(fields[key]) end
        if key=='raw' then return fields end
        return fields[key]
    end,__newindex=function(_,key,value)
        assert(key=='passiveSkillIdList' or key=='equipSkillList','Unexpected save mutation: '..key)
        if active then
            writeCount=writeCount+1
            if key=='equipSkillList' and failUnit==fields.UnitId then
                if not persistentFailure then failUnit=nil end
                error('injected write failure')
            end
        end
        if writerBroken then return end
        fields[key]=copy(value)
    end})
end
local nextAddress=100
local function object(name,fields)
    nextAddress=nextAddress+1;fields=fields or {};fields.address=nextAddress
    fields.IsValid=function() return true end
    fields.GetAddress=function() return fields.address end
    fields.GetFullName=function() return name end
    return fields
end
local function saved(rows)
    return object('CPP_MuchaGameSaveData',{
        visionList=array({{ID=13530},{ID=13531},{ID=13503},{ID=13105}}),unitParameterList=array(rows),
        untouched={money=7381,quests={1,7},playTime=58300}})
end
local function sample(id,passives,equipment)
    return unit({UnitId=id,passiveSkillIdList=passives,equipSkillList=equipment,
        Experience=5013,HitPoint=319,MagicPoint=58,activeSkillIdList={400330},equipVisionId=13530},true)
end
units={sample(1001,{1316,1333,1009},{1316,1009,-1,1333}),
       sample(1002,{1333},{1333,-1}),sample(1003,{1316,1364},{1316}),
       sample(1004,{1009},{1009})}
saveA=saved(units);activeSave=saveA
levels={[1001]={[13530]=5,[13531]=9},[1002]={[13530]=4,[13531]=8,[13503]=9},
        [1003]={[13530]=9,[13531]=0},[1004]={[13530]=5,[13531]=9}}
local manager=object('CPP_MuchaSaveDataManager',{})
setmetatable(manager,{__index=function(_,key) if key=='m_pGameSaveData' then return activeSave end end})
local function property(name,kind)
    return {GetFullName=function() return (kind or 'IntProperty')..' /Script/mucha.CPP_BFL_Vision:GetSynchroMasteryLevel.'..name end,
            GetFName=function() return {ToString=function() return name end} end}
end
local rankFunction=object('Function GetSynchroMasteryLevel',{})
rankFunction.ForEachProperty=function(_,visit)
    if customSignature then
        for _,item in ipairs(customSignature) do visit(property(table.unpack(item))) end
        return
    end
    if reverseArguments then visit(property('UnitId'));visit(property('VisionId'))
    elseif prefixedArguments then visit(property('TargetVisionId'));visit(property('InUnitId'))
    else visit(property('ID'));visit(property('UnitId')) end
    if signatureBroken then visit(property('UnexpectedId')) end
    visit(property('ReturnValue'))
end
local rankOwner=object('Default__CPP_BFL_Vision',{})
rankOwner.GetSynchroMasteryLevel=function(_,a,b)
    local uid,vid=reverseArguments and a or b,reverseArguments and b or a
    rankCalls[#rankCalls+1]={uid,vid}
    if changeSaveDuringRank then activeSave=saved({});changeSaveDuringRank=false end
    return (levels[uid] or {})[vid] or 0
end
local class=object('Class CPP_MuchaGameSaveData',{})
local transient=object('Package /Engine/Transient',{})
function StaticFindObject(path)
    if path=='/Script/mucha.CPP_BFL_Vision:GetSynchroMasteryLevel' then return rankFunction end
    if path=='/Script/mucha.Default__CPP_BFL_Vision' then return rankOwner end
    if path=='/Script/mucha.CPP_MuchaGameSaveData' then return class end
    if path=='/Engine/Transient' then return transient end
    error('Unsupported lookup: '..path)
end
function FindAllOf(name) assert(name=='CPP_MuchaSaveDataManager');return {manager} end
function StaticConstructObject(c,outer)
    assert(c==class and outer==transient);probeCount=probeCount+1
    local rows={}
    return setmetatable(object('Transient writer check',{}),{
        __index=function(_,key) if key=='unitParameterList' then
            if detachedProbe and rows[1] then return array({unit(copy(rows[1].raw),false)}) end
            return array(rows)
        end end,
        __newindex=function(_,key,value)
            assert(key=='unitParameterList');if writerBroken then return end
            rows={};for _,v in ipairs(value) do rows[#rows+1]=unit(copy(v),false) end
        end})
end
function detach_save_rows()
    saveA.unitParameterList={ForEach=function(_,visit)
        for i,row in ipairs(units) do visit(i-1,ref(unit(copy(row.raw),true))) end
    end}
end
function RegisterHook(path,pre,post) hooks[path]={pre,post};return 1,2 end
function RegisterLoadMapPostHook(callback) mapHooks[#mapHooks+1]=callback end
function ExecuteInGameThread(fn) queue[#queue+1]=fn end
function LoopAsync() error('Polling is forbidden') end
function RegisterLoopInGameThread() error('Polling is forbidden') end
function print(text) logs[#logs+1]=text end
function drain() while #queue>0 do local f=table.remove(queue,1);f() end end
function load() hooks['/Script/mucha.CPP_BFL_SaveData:ApplySaveGameData'][2]();drain() end
function check_case(name)
    if name=='migrate' then
        drain()
        assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364,1346}))
        assert(same(units[1].raw.equipSkillList,{-1,1009,-1,1333}))
        assert(same(units[2].raw.passiveSkillIdList,{1333}),'Unmastered ranks must grant nothing')
        assert(same(units[3].raw.passiveSkillIdList,{1364}),'Known Wind must not duplicate')
        assert(same(units[3].raw.equipSkillList,{-1}))
        assert(same(units[4].raw.passiveSkillIdList,{1009,1364,1346}),'Mastered rank backfills without old ID')
        for _,u in ipairs(units) do
            assert(u.Experience==5013 and u.HitPoint==319 and u.MagicPoint==58 and u.equipVisionId==13530)
            assert(same(u.activeSkillIdList,{400330}))
        end
        assert(saveA.untouched.money==7381 and saveA.untouched.playTime==58300)
        assert(levels[1001][13530]==5 and levels[1001][13531]==9)
        assert(probeCount==1)
        local calls=#rankCalls
        for _=1,20 do hooks['/Script/mucha.CPP_BFL_SaveDataUnit:GetMasterPassiveSkillList'][1]() end
        drain();assert(#rankCalls==calls,'Migration must not rescan every menu read')
        load();assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364,1346}));assert(probeCount==1)
        local u=sample(1002,{1316},{1316});activeSave=saved({u});levels[1002][13530]=9
        load();assert(same(u.raw.passiveSkillIdList,{1364}));assert(same(u.raw.equipSkillList,{-1}))
        assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364,1346}),'Switching saves must not mutate the previous slot')
    elseif name=='failure' then
        drain()
        assert(same(units[1].raw.passiveSkillIdList,{1316,1333,1009}))
        assert(same(units[1].raw.equipSkillList,{1316,1009,-1,1333}))
        assert(same(units[3].raw.passiveSkillIdList,{1316,1364}))
        assert(same(units[4].raw.passiveSkillIdList,{1009}))
        assert(#logs>0 and logs[#logs]:find('not applied'))
    elseif name=='map-fallback' then
        drain()
        local u=sample(1002,{1316},{1316});activeSave=saved({u});levels[1002][13530]=9
        -- Deliberately skip the native ApplySaveGameData hook.
        mapHooks[1]();drain()
        assert(same(u.raw.passiveSkillIdList,{1364}))
        assert(same(u.raw.equipSkillList,{-1}))
    elseif name=='wind-only' then
        drain()
        assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364}))
        assert(same(units[4].raw.passiveSkillIdList,{1009,1364}))
    elseif name=='earth-only' then
        drain()
        assert(same(units[1].raw.passiveSkillIdList,{1316,1333,1009,1346}))
        assert(same(units[1].raw.equipSkillList,{1316,1009,-1,1333}))
        assert(same(units[4].raw.passiveSkillIdList,{1009,1346}))
    else error('Unknown fixture case') end
end
