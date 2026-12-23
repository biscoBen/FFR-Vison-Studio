-- F8-only read-only Cover duration survey. No hooks, timers or gameplay writes.
local runtime={readerRevision=2,pending=false,captures=0,lines=0,schemas={},scalars={}}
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
-- Native returned arrays can be Lua tables or UE4SS arrays exposing ForEach.
-- GetArrayNum is not part of the array interface in the returned game capture.
local function each_array(array,maximum,visit)
    assert(array~=nil,'Native array unavailable')
    local count=0
    local function item(value)
        count=count+1
        assert(count<=maximum,'Native array exceeds capture bounds')
        visit(unwrap(value))
    end
    if type(array)=='table' and type(array.ForEach)~='function' then
        for _,value in ipairs(array) do item(value) end
    else array:ForEach(function(_,value) item(value) end) end
    return count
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
            local field=full:match('[:%.]([%w_]+)$')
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
    emit('CAPTURE',{'number='..runtime.captures,'reader=2'})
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
    -- GetLifeTurn was verified as an IntProperty getter in the returned capture.
    -- It is a getter, not a reflected duration field; log its current value.
    local lifeReadable=signature('/Script/mucha.CPP_ContEffect:GetLifeTurn','IntProperty')
    local unitClass=StaticFindObject('/Script/mucha.CPP_UnitParameter')
    local coverClass=StaticFindObject('/Script/mucha.CPP_ContFxCover')
    local function unit_reference(object)
        object=unwrap(object)
        if not live(object) then return '-' end
        if live(unitClass) and object:IsA(unitClass) then return tostring(object:GetUnitId()) end
        return name(object)
    end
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
    local parties,effects,relevant,lifetimes=0,0,0,0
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
                    local identities={}
                    local count=each_array(parameter:GetContEffectList(),256,function(effect)
                        if runtime.lines>=1800 then return end
                        if not live(effect) then return end
                        read('effect record',function()
                            local data=effect:GetEffectData()
                            local effectId,effectType,base,proceed=data.ID,data.EffectType,data.effectEndActionNum,data.proceedTiming
                            effects=effects+1
                            identities[#identities+1]=tostring(effectId)
                            if effectId~=19026 and effectId~=19043 and effectId~=19044 and
                                tostring(effectType)~='Cover' and tostring(effectType)~='ExtendEffectTurn' then return end
                            relevant=relevant+1
                            local life='unavailable'
                            if lifeReadable then
                                local value=read('live Cover/extension lifetime',function()
                                    local number=effect:GetLifeTurn()
                                    assert(type(number)=='number' and number%1==0 and number>=-2147483648 and
                                        number<=2147483647,'Unsupported native lifetime value')
                                    return number
                                end)
                                if value~=nil then life=tostring(value);lifetimes=lifetimes+1 end
                            end
                            emit('EFFECT',{'unit='..id,'id='..tostring(effectId),'type='..tostring(effectType),
                                'baseTurns='..tostring(base),'lifeTurns='..life,'tick='..tostring(proceed),
                                'status='..tostring(data.statusCondition),name(effect)})
                            read('effect source and holder',function()
                                emit('HOLDER',{'unit='..id,'id='..tostring(effectId),
                                    'actionUnit='..unit_reference(effect.m_pActionUnitParameter),
                                    'targetUnit='..unit_reference(effect.m_pTargetUnitParameter)})
                                if live(coverClass) and effect:IsA(coverClass) then
                                    emit('COVER_TARGET',{'unit='..id,'target='..unit_reference(effect.m_pCoverTarget)})
                                end
                            end)
                            read('effect parameters',function()
                                local parameters={}
                                each_array(data.ParamList,32,function(value) parameters[#parameters+1]=tostring(value) end)
                                emit('PARAMETERS',{'unit='..id,'id='..tostring(effectId),table.concat(parameters,',')})
                            end)
                            effect_fields(effect)
                        end)
                    end)
                    emit('PARTY_EFFECTS',{'unit='..id,'arrayEntries='..count,'ids='..table.concat(identities,',')})
                end)
            end
        end
    end
    emit('CAPTURE_END',{'number='..runtime.captures,'partyParameters='..parties,'effects='..effects,
        'relevant='..relevant,'lifetimeReads='..lifetimes,'reader=2','lines='..runtime.lines})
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
emit('READY',{'reader=2; native table/ForEach arrays; live GetLifeTurn getter',
    'F8 only; 4 captures maximum; no gameplay changes'})
