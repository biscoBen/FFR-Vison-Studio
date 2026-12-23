-- F8-only read-only Cover duration survey. No hooks, timers or gameplay writes.
local runtime={pending=false,captures=0,lines=0,schemas={},scalars={}}
_G.FFRStudioCoverDurationObserver=runtime
local function emit(kind,fields)
    if runtime.lines>=1800 then return end
    if runtime.lines==1799 then kind='LIMIT';fields={'total line budget reached'} end
    runtime.lines=runtime.lines+1
    print('[FFR Cover Duration] '..kind..' | '..table.concat(fields or {},' | ')..'\n')
end
local function read(label,fn)
    local ok,value=pcall(fn)
    if ok then return value end
    emit('UNAVAILABLE',{label,tostring(value):gsub('[\r\n|]',' '):sub(1,180)})
end
local function valid(o)
    return o~=nil and (type(o)=='table' or type(o)=='userdata') and o:IsValid()
end
local function live(o) return valid(o) and not o:HasAnyFlags(0x18000) end
local function name(o) return live(o) and o:GetFullName() or '-' end
local function unwrap(o)
    if (type(o)=='table' or type(o)=='userdata') and type(o.get)=='function' then return o:get() end
    return o
end
local function signature(path,allowed)
    local fn=StaticFindObject(path)
    if not live(fn) then emit('FUNCTION_MISSING',{path});return false end
    local kinds={}
    fn:ForEachProperty(function(p) kinds[#kinds+1]=p:GetFullName():match('^(%w+)') end)
    local result=table.concat(kinds,',')
    emit('SIGNATURE',{path,result})
    if type(allowed)=='string' then return result==allowed end
    for _,a in ipairs(allowed) do if result==a then return true end end
    return false
end
local numeric={IntProperty=true,Int64Property=true,UInt32Property=true,
    UInt64Property=true,FloatProperty=true,DoubleProperty=true,ByteProperty=true,BoolProperty=true}
local function schema(object,isClass)
    local kind=isClass and object or object:GetClass()
    if not live(kind) then return end
    local key=name(kind)
    if runtime.schemas[key] then return key end
    runtime.schemas[key]=true
    runtime.scalars[key]={}
    local seen={}
    for depth=1,10 do
        if not live(kind) or seen[name(kind)] or name(kind):find('CoreUObject.Object',1,true) then break end
        seen[name(kind)]=true
        emit('CLASS',{key,'depth='..depth,name(kind)})
        local fields=0
        kind:ForEachProperty(function(p)
            if runtime.lines>=1800 then return true end
            fields=fields+1
            if fields>160 then emit('LIMIT',{'class properties',name(kind)});return true end
            local full=p:GetFullName()
            emit('PROPERTY',{full})
            local field=full:match('%.([%w_]+)$')
            if field and numeric[full:match('^(%w+)')] then
                runtime.scalars[key][#runtime.scalars[key]+1]=field
            end
        end)
        local functions=0
        kind:ForEachFunction(function(fn)
            if runtime.lines>=1800 then return true end
            functions=functions+1
            if functions>100 then emit('LIMIT',{'class functions',name(kind)});return true end
            local parts={fn:GetFullName()}
            fn:ForEachProperty(function(p) parts[#parts+1]=p:GetFullName() end)
            emit('FUNCTION',parts)
        end)
        kind=kind:GetSuperStruct()
    end
    return key
end
local function effect_fields(effect)
    local key=schema(effect)
    for _,field in ipairs(runtime.scalars[key] or {}) do
        read('scalar '..field,function()
            local value=effect[field]
            if type(value)=='number' or type(value)=='boolean' then
                emit('VALUE',{name(effect),field,tostring(value)})
            end
        end)
    end
end
local function snapshot()
    runtime.captures=runtime.captures+1
    emit('CAPTURE',{'number='..runtime.captures})
    local active=false
    for i,ui in ipairs(FindAllOf('CPP_UI_BattleSubsystem') or {}) do
        if i>16 then emit('LIMIT',{'battle UI candidates'});break end
        if live(ui) and not name(ui):find('Default__',1,true) and ui.bDuringBattle then
            active=true
            emit('BATTLE',{'phase='..tostring(ui.BtlPhaseType),'actionUnit='..tostring(ui.CurrentActionUnitUniqueId)})
        end
    end
    local readable=true
    for path,expected in pairs({
        ['/Script/mucha.CPP_UnitParameter:GetRelation']={'ByteProperty','EnumProperty'},
        ['/Script/mucha.CPP_UnitParameter:GetUnitId']='IntProperty',
        ['/Script/mucha.CPP_UnitParameter:GetContEffectList']='ArrayProperty',
        ['/Script/mucha.CPP_ContEffect:GetEffectData']='StructProperty',
    }) do if not signature(path,expected) then readable=false end end
    -- Observe real class declarations even when the old method path is absent.
    for _,path in ipairs({'/Script/mucha.CPP_ContEffect','/Script/mucha.CPP_ContFxCover',
        '/Script/mucha.CPP_ContFxExtendEffectTurn'}) do
        local kind=StaticFindObject(path)
        if live(kind) then
            read('class schema '..path,function() schema(kind,true) end)
        end
    end
    if not active then emit('NO_BATTLE',{}) end
    if not readable then emit('SIGNATURE_MISMATCH',{'effect reads skipped'}) end
    local parties,effects=0,0
    if active and readable then
        for i,parameter in ipairs(FindAllOf('CPP_BtlUnitParameter') or {}) do
            if runtime.lines>=1800 then break end
            if i>64 then emit('LIMIT',{'battle parameter candidates'});break end
            if live(parameter) and not name(parameter):find('Default__',1,true) then
                read('party effects',function()
                    if parameter:GetRelation()~=1 then return end
                    local id=parameter:GetUnitId()
                    if id<1001 or id>1008 then return end
                    parties=parties+1
                    if parties>16 then emit('LIMIT',{'party parameter candidates'});return end
                    emit('PARTY',{'unit='..id,name(parameter)})
                    local array=parameter:GetContEffectList()
                    local count=array:GetArrayNum()
                    assert(type(count)=='number' and count>=0 and count<=256,'Unexpected native effect count')
                    array:ForEach(function(_,wrapped)
                        if runtime.lines>=1800 then return end
                        local effect=unwrap(wrapped)
                        if not live(effect) then return end
                        local data=effect:GetEffectData()
                        local effectId,effectType,base,proceed=data.ID,data.EffectType,data.effectEndActionNum,data.proceedTiming
                        effects=effects+1
                        emit('EFFECT',{'unit='..id,'id='..tostring(effectId),'type='..tostring(effectType),
                            'baseTurns='..tostring(base),'tick='..tostring(proceed),name(effect)})
                        if effectId==19026 or effectId==19043 or effectId==19044 or
                            tostring(effectType)=='Cover' or tostring(effectType)=='ExtendEffectTurn' then
                            effect_fields(effect)
                        end
                    end)
                end)
            end
        end
    end
    emit('CAPTURE_END',{'number='..runtime.captures,'partyParameters='..parties,'effects='..effects,
        'lines='..runtime.lines})
end
runtime.queued=function()
    runtime.pending=false
    if runtime.captures>=4 then return end
    read('snapshot',snapshot)
end
runtime.key=function()
    if runtime.pending or runtime.captures>=4 then return end
    runtime.pending=true
    local ok,message=pcall(ExecuteInGameThread,runtime.queued)
    if not ok then runtime.pending=false;emit('QUEUE_UNAVAILABLE',{tostring(message)}) end
end
RegisterKeyBind(Key.F8,runtime.key)
emit('READY',{'F8 only; 4 captures maximum; no gameplay changes'})
