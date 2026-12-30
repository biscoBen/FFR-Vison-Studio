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
failUnit=nil;writerBroken=false;signatureBroken=false;reverseArguments=false;prefixedArguments=false
writeCount=0;emptyCount=0;forbiddenCount=0;scans=0;rankReads=0;logs={};hooks={};queue={}
rankCalls={};ownershipCalls={};mapPreHooks={};mapHooks={};changeSaveDuringRank=false
local function forbidden(message)
    forbiddenCount=forbiddenCount+1
    error(message)
end
-- UE4SS TArray numeric access is one-based. Use a fresh wrapper on each
-- property read so assertions check the stored list, not wrapper identity.
local function array(raw,field,id)
    local function write()
        if not field then forbidden('The party array is read-only') end
        writeCount=writeCount+1
        if field=='equipSkillList' and failUnit==id then
            if not persistentFailure then failUnit=nil end
            error('injected write failure')
        end
    end
    local function empty()
        if field~='passiveSkillIdList' then forbidden('Only a shrinking learned list may be emptied') end
        emptyCount=emptyCount+1
        write()
        if not writerBroken then for i=#raw,1,-1 do raw[i]=nil end end
    end
    return setmetatable({Empty=empty},{
        __len=function() return #raw end,
        __index=function(_,key)
            if key=='ForEach' then forbidden('Use numeric reads for native arrays') end
            if type(key)~='number' then return nil end
            assert(key%1==0 and key>=1 and key<=#raw,'Invalid native array read')
            return raw[key]
        end,
        __newindex=function(_,key,value)
            assert(type(key)=='number' and key%1==0 and key>=1 and key<=#raw+1,'Invalid native array write')
            assert(type(value)=='number' and value%1==0 and value>=-1 and value<=2147483647)
            if field=='equipSkillList' and key>#raw then forbidden('Equipment slots cannot grow') end
            write()
            if not writerBroken then raw[key]=value end
        end,
    })
end
local function unit(fields)
    return setmetatable({}, {__index=function(_,key)
        if key=='passiveSkillIdList' or key=='equipSkillList' then return array(fields[key],key,fields.UnitId) end
        if key=='raw' then return fields end
        return fields[key]
    end,__newindex=function(_,key)
        forbidden('Unexpected whole-field mutation: '..key)
    end})
end
local nextAddress=100
local function object(name,fields)
    nextAddress=nextAddress+1;fields=fields or {};fields.address=nextAddress
    fields.IsValid=function(self) return not self.invalid end
    fields.HasAnyFlags=function(self,mask) return ((self.flags or 0) & mask)~=0 end
    fields.GetAddress=function() return fields.address end
    fields.GetFullName=function() return name end
    return fields
end
local function saved(rows)
    return setmetatable(object('CPP_MuchaGameSaveData',{
        owned={[13530]=true,[13531]=true,[13503]=true,[13105]=true},
        untouched={money=7381,quests={1,7},playTime=58300}}),{
        __index=function(_,key)
            if key=='visionList' then forbidden('Use the native ownership lookup') end
            if key=='unitParameterList' then
                if detachedRows then
                    local copies={}
                    for i,row in ipairs(rows) do copies[i]=unit(copy(row.raw)) end
                    return array(copies)
                end
                return array(rows)
            end
        end,
        __newindex=function(self,key,value)
            if key=='unitParameterList' or key=='visionList' then forbidden('Whole save arrays cannot be assigned') end
            rawset(self,key,value)
        end,
    })
end
local function sample(id,passives,equipment)
    return unit({UnitId=id,JoinStatus=0,IsUsable=true,passiveSkillIdList=passives,equipSkillList=equipment,
        Experience=5013,HitPoint=319,MagicPoint=58,activeSkillIdList={400330},equipVisionId=13530})
end
units={sample(1001,{1316,1333,1009},{1316,1009,-1,1333}),
       sample(1002,{1333},{1333,-1}),sample(1003,{1316,1364},{1316}),
       sample(1004,{1009},{1009})}
saveA=saved(units);activeSave=saveA
levels={[1001]={[13530]=5,[13531]=9},[1002]={[13530]=4,[13531]=8,[13503]=9},
        [1003]={[13530]=9,[13531]=0},[1004]={[13530]=5,[13531]=9}}
manager=object('CPP_MuchaSaveDataManager',{})
setmetatable(manager,{__index=function(_,key) if key=='m_pGameSaveData' then return activeSave end end})
local function property(name,kind,method)
    return {GetFullName=function() return (kind or 'IntProperty')..' /Script/mucha.CPP_BFL_Vision:'..(method or 'GetSynchroMasteryLevel')..':'..name end,
            GetFName=function() return {ToString=function() return name end} end}
end
local rankFunction=object('Function GetSynchroMasteryLevel',{})
rankFunction.ForEachProperty=function(_,visit)
    rankReads=rankReads+1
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
local hasVision=object('Function HasVision')
function hasVision:ForEachProperty(visit)
    visit(property('ID','IntProperty','HasVision'))
    visit(property('ReturnValue',ownershipResultType or 'BoolProperty','HasVision'))
end
function rankOwner:HasVision(id)
    ownershipCalls[#ownershipCalls+1]=id
    if unknownOwnership then return nil end
    return activeSave.owned[id]==true
end
local actorPath='/Game/Map/Dng/07Mys/Mys_PL.Mys_PL:PersistentLevel.BP_MapUnit_Player_C_1'
local playable=object('Class CPP_MapUnit_Playable')
local inputClass=object('Class CPP_InputManager')
local menuClass=object('Class CPP_MainMenuSubsystem')
function new_actor()
    local player=object('BP_MapUnit_Player_C '..actorPath,{m_IsEnableMovement=true,input=true,paused=false})
    function player:IsA(class) return not self.wrongClass and class==playable end
    function player:IsEnableUnitInput() return self.input end
    function player:IsPaused() return self.paused end
    return player
end
actor=new_actor()
input=object('CPP_InputManager',{enabled=true})
menu=object('CPP_MainMenuSubsystem',{open=false,bIsTransitioning=false})
function input:IsEnableInput() return self.enabled end
function menu:IsOpenMenu() return self.open end
local map=object('Default__CPP_BFL_Map')
function map:IsDuringEncount() return inBattle==true end
function map:GetPlayerMapUnit() return actor end
local talk=object('Default__CPP_BFL_TalkEvent')
function talk:IsPlayingEvent() return event==true end
local systems=object('Default__SubsystemBlueprintLibrary')
function systems:GetWorldSubsystem(player,class)
    assert(player==actor,'Subsystem lookup used a stale field actor')
    if class==inputClass then return input end
    if class==menuClass then return menu end
    error('Unsupported subsystem lookup')
end
local objects={
    ['/Script/mucha.CPP_BFL_Vision:GetSynchroMasteryLevel']=rankFunction,
    ['/Script/mucha.CPP_BFL_Vision:HasVision']=hasVision,
    ['/Script/mucha.Default__CPP_BFL_Vision']=rankOwner,
    ['/Script/mucha.CPP_MapUnit_Playable']=playable,
    ['/Script/mucha.Default__CPP_BFL_Map']=map,
    ['/Script/mucha.Default__CPP_BFL_TalkEvent']=talk,
    ['/Script/Engine.Default__SubsystemBlueprintLibrary']=systems,
    ['/Script/mucha.CPP_InputManager']=inputClass,
    ['/Script/mucha.CPP_MainMenuSubsystem']=menuClass,
}
function StaticFindObject(path)
    if path==actorPath then return actor end
    return assert(objects[path],'Unsupported lookup: '..path)
end
function FindAllOf(name)
    assert(name=='CPP_MuchaSaveDataManager')
    scans=scans+1
    return {manager}
end
function StaticConstructObject() forbidden('Creating a temporary save is forbidden') end
function RegisterHook(path,pre,post)
    if hooks[path] then forbidden('Duplicate hook: '..path) end
    hooks[path]={pre,post}
    return 1,2
end
function RegisterLoadMapPreHook(callback) mapPreHooks[#mapPreHooks+1]=callback end
function RegisterLoadMapPostHook(callback) mapHooks[#mapHooks+1]=callback end
function ExecuteInGameThread(fn) queue[#queue+1]=fn end
function LoopAsync() forbidden('Polling is forbidden') end
function RegisterLoopInGameThread() forbidden('Polling is forbidden') end
function print(text) logs[#logs+1]=text end
function drain()
    while #queue>0 do local f=table.remove(queue,1);f() end
    assert(forbiddenCount==0,'A forbidden native access was attempted')
end
function apply()
    local hook=hooks['/Script/mucha.CPP_BFL_SaveData:ApplySaveGameData']
    hook[1](nil,ref(0));hook[2](nil,ref(0))
end
function move()
    local hook=hooks['/Script/mucha.CPP_MapUnit_Playable:InputMove']
    hook[2](ref(actor))
end
function enable_encounter_fixture()
    Key={F7=7}
    function RegisterKeyBind(key,callback) assert(key==Key.F7 and type(callback)=='function') end
    function LoopInGameThreadWithDelay(delay,callback)
        assert(delay==100 and type(callback)=='function')
    end
    for _,name in ipairs({'CPP_BFL_TalkEvent:PlayEvent','CPP_MapTransitionTrigger:ExecuteTransition','CPP_MapManager:Encount'}) do
        objects['/Script/mucha.'..name]=object('Function '..name)
    end
end
function walk() move();drain() end
function load() apply();walk() end
function assert_untouched()
    assert(scans==0 and rankReads==0 and #ownershipCalls==0 and #rankCalls==0,
        'Accessed save data or mastery functions before a playable field was confirmed')
    assert(writeCount==0 and forbiddenCount==0)
end
function check_case(name)
    walk()
    if name=='migrate' then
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
        local calls,reads,writes=#rankCalls,scans,writeCount
        for _=1,20 do walk() end
        assert(#rankCalls==calls and scans==reads,'Migration must not rescan every movement')
        load();assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364,1346}))
        assert(writeCount==writes,'Loading a migrated save repeated the writes')
        local u=sample(1002,{1316},{1316});activeSave=saved({u});levels[1002][13530]=9
        load();assert(same(u.raw.passiveSkillIdList,{1364}));assert(same(u.raw.equipSkillList,{-1}))
        assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364,1346}),'Switching saves must not mutate the previous slot')
    elseif name=='failure' then
        assert(same(units[1].raw.passiveSkillIdList,{1316,1333,1009}))
        assert(same(units[1].raw.equipSkillList,{1316,1009,-1,1333}))
        assert(same(units[2].raw.passiveSkillIdList,{1333}) and same(units[2].raw.equipSkillList,{1333,-1}))
        assert(same(units[3].raw.passiveSkillIdList,{1316,1364}) and same(units[3].raw.equipSkillList,{1316}))
        assert(same(units[4].raw.passiveSkillIdList,{1009}) and same(units[4].raw.equipSkillList,{1009}))
        assert(#logs>0 and logs[#logs]:find('not applied'))
    elseif name=='map-fallback' then
        local u=sample(1002,{1316},{1316});activeSave=saved({u});levels[1002][13530]=9
        -- Deliberately skip the native ApplySaveGameData hook.
        local previous=scans
        mapPreHooks[1]();mapHooks[1]();drain()
        assert(scans==previous and same(u.raw.passiveSkillIdList,{1316}))
        walk()
        assert(same(u.raw.passiveSkillIdList,{1364}))
        assert(same(u.raw.equipSkillList,{-1}))
    elseif name=='wind-only' then
        assert(same(units[1].raw.passiveSkillIdList,{1333,1009,1364}))
        assert(same(units[4].raw.passiveSkillIdList,{1009,1364}))
    elseif name=='earth-only' then
        assert(same(units[1].raw.passiveSkillIdList,{1316,1333,1009,1346}))
        assert(same(units[1].raw.equipSkillList,{1316,1009,-1,1333}))
        assert(same(units[4].raw.passiveSkillIdList,{1009,1346}))
    else error('Unknown fixture case') end
end
