-- Synthetic native objects, using the declarations in the returned capture.
messages={};keys={};queued={};inThread=false;nativeReads=0;lifeReads=0;arrayReads=0
arrayShape='native';life=3;effectFlags=0;duringBattle=true;emptyEffects=false;overflow=false
brokenRecord=false;signatureBroken=false
local function native_read() assert(inThread,'Native reads must be on game thread');nativeReads=nativeReads+1 end
local function object(label,fields)
    fields=fields or {}
    fields.IsValid=function() native_read();return true end
    fields.HasAnyFlags=function() native_read();return effectFlags~=0 and label:find('CoverInstance',1,true)~=nil end
    fields.GetFullName=function() native_read();return label end
    return setmetatable({}, {__index=fields,__newindex=function() error('Unexpected gameplay write') end})
end
function print(text) messages[#messages+1]=text end
function RegisterKeyBind(key,fn) assert(key==8);keys[key]=fn end
function ExecuteInGameThread(fn) queued[#queued+1]=fn end
function RegisterHook() error('Native hooks are forbidden') end
function LoopAsync() error('Polling is forbidden') end
function LoopInGameThreadWithDelay() error('Polling is forbidden') end
io=nil;os=nil
Key={F8=8}
function flush()
    while #queued>0 do local fn=table.remove(queued,1);inThread=true;fn();inThread=false end
end
function press() keys[8]();flush() end
function contains(text) return table.concat(messages):find(text,1,true)~=nil end
local function wrap(value) return {get=function() return value end} end
local function array(values)
    if arrayShape=='table' then
        local result={};for i,value in ipairs(values) do result[i]=wrap(value) end;return result
    end
    -- Deliberately exposes ForEach, without the nonexistent GetArrayNum method.
    return {ForEach=function(_,visit) for i,value in ipairs(values) do
        if visit(i-1,wrap(value))==true then break end
    end end}
end
local classes={}
local function reflected_property(full) return object(full) end
for _,name in ipairs({'CPP_UnitParameter','CPP_ContEffect','CPP_ContFxCover','CPP_ContFxExtendEffectTurn'}) do
    local fields={}
    fields.ForEachProperty=function(_,visit)
        for _,full in ipairs(returnedProperties[name] or {}) do visit(reflected_property(full)) end
        if name=='CPP_ContFxCover' then visit(reflected_property('IntProperty /Script/mucha.CPP_ContFxCover:m_VisibleCounter')) end
    end
    fields.ForEachFunction=function(_,visit)
        if name=='CPP_ContEffect' then
            for _,method in ipairs({'GetLifeTurn','GetEffectData','GetTargetUnitParameter','GetStatusCondition'}) do
                local path='/Script/mucha.CPP_ContEffect:'..method
                visit(object('Function '..path,{ForEachProperty=function(_,v)
                    local kind=returnedFunctions[path] or (method=='GetTargetUnitParameter' and 'ObjectProperty' or 'EnumProperty')
                    v(reflected_property(kind..' '..path..':ReturnValue'))
                end}))
            end
        end
    end
    fields.GetSuperStruct=function() if name=='CPP_ContFxCover' or name=='CPP_ContFxExtendEffectTurn' then return classes.CPP_ContEffect end end
    classes[name]=object('Class /Script/mucha.'..name,fields)
end
function StaticFindObject(path)
    native_read()
    if path:find(':',1,true) then
        local kind=returnedFunctions[path]
        if not kind then return nil end
        return object('Function '..path,{ForEachProperty=function(_,visit)
            visit(reflected_property((signatureBroken and path:find('GetLifeTurn',1,true) and 'FloatProperty' or kind)..' '..path..':ReturnValue'))
        end})
    end
    return classes[path:match('%.([^%.]+)$')]
end
local units={}
local effects={}
local function effect(identity,owner,target,isCover)
    local fields={}
    fields.GetClass=function() return isCover and classes.CPP_ContFxCover or classes.CPP_ContFxExtendEffectTurn end
    fields.IsA=function(_,kind) return isCover and kind==classes.CPP_ContFxCover end
    fields.GetEffectData=function()
        native_read()
        if brokenRecord and identity==19026 then error('retiring data record') end
        return {ID=identity,EffectType=isCover and 'Cover' or 'ExtendEffectTurn',effectEndActionNum=isCover and 2 or -1,
            proceedTiming=isCover and 'BeginTurn' or 'None',statusCondition=isCover and 'CoverAll' or 'None',
            ParamList=array(isCover and {2,0,-1,-1,-1,19} or {1,3,-1,identity==19044 and 1 or -1})}
    end
    fields.GetLifeTurn=function() native_read();lifeReads=lifeReads+1;return isCover and life or -1 end
    fields.m_VisibleCounter=7
    fields.m_pActionUnitParameter=owner;fields.m_pTargetUnitParameter=target
    if isCover then fields.m_pCoverTarget=owner end
    return object((isCover and 'CoverInstance' or 'ExtensionInstance')..identity,fields)
end
for _,identity in ipairs({1004,1008,1006,1005}) do
    units[#units+1]=object('CPP_BtlUnitParameter Unit'..identity,{
        IsA=function(_,kind) return kind==classes.CPP_UnitParameter end,
        GetUnitId=function() native_read();return identity end,
        GetRelation=function() native_read();return 1 end,
        GetContEffectList=function()
            native_read();arrayReads=arrayReads+1
            if emptyEffects or identity~=1004 then return array({}) end
            if overflow then local values={};for i=1,257 do values[i]=effects[2] end;return array(values) end
            return array(effects)
        end})
end
effects={effect(19026,units[1],units[3],true),effect(19043,units[1],units[1]),effect(19044,units[1],units[1])}
local ui=object('CPP_UI_BattleSubsystem Runtime',{BtlPhaseType=0,CurrentActionUnitUniqueId=0})
function FindAllOf(kind)
    native_read()
    if kind=='CPP_UI_BattleSubsystem' then
        return {setmetatable({}, {__index=function(_,key) if key=='bDuringBattle' then return duringBattle end;return ui[key] end,
            __newindex=function() error('Unexpected battle write') end})}
    end
    assert(kind=='CPP_BtlUnitParameter');return units
end
function check_reader()
    assert(contains('READY | reader=2'))
    assert(contains('id=19026 | type=Cover | baseTurns=2 | lifeTurns=3'))
    assert(contains('id=19043 | type=ExtendEffectTurn | baseTurns=-1 | lifeTurns=-1'))
    assert(contains('id=19044 | type=ExtendEffectTurn | baseTurns=-1 | lifeTurns=-1'))
    assert(contains('HOLDER | unit=1004 | id=19026 | actionUnit=1004 | targetUnit=1006'))
    assert(contains('COVER_TARGET | unit=1004 | target=1004'))
    assert(contains('PARTY_EFFECTS | unit=1004 | arrayEntries=3 | ids=19026,19043,19044'))
    assert(contains('m_VisibleCounter | 7'),'Colon-qualified scalar names must be recognized')
    assert(contains('lifetimeReads=3'))
    assert(not contains('UNAVAILABLE'))
end
