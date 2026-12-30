-- Session-only native Dragon Seal effects on map parameters. Never changes
-- equipment, learned skills, save data, encounter groups or battle transitions.
local config = require('config')
if config.encounterToggle ~= 1 then return end
local runtime = {disabled=false, hooks={}, effects={}, observed={}}
_G.FFRStudioEncounterToggle = runtime
local display, lastError, holdStart, held, painted
local function valid(o)
    return o ~= nil and (type(o)=='userdata' or type(o)=='table') and o:IsValid()
end
local function live(o)
    -- The loader still accepts a UObject between BeginDestroy and deletion.
    -- No actor/HUD property or function lookup is safe in that interval.
    return valid(o) and not o:HasAnyFlags(0x18000)
end
local function native(name)
    local object=StaticFindObject('/Script/'..name)
    assert(valid(object),'Native object unavailable: '..name)
    return object
end
local function log(s) print('[FFR encounters] '..s..'\n') end
local function same(a,b) return live(a) and live(b) and a:GetAddress()==b:GetAddress() end
local function identity(object)
    return {path=object:GetFullName():match('^[^ ]+ (.+)$') or object:GetFullName(),address=object:GetAddress()}
end
local function resolve(saved)
    if not saved then return end
    local object=StaticFindObject(saved.path)
    if live(object) and object:GetAddress()==saved.address then return object end
end
local function hud_live(object)
    return live(object) and live(object:GetClass())
end
local function unwrap(value)
    if (type(value)=='userdata' or type(value)=='table') and type(value.get)=='function' then
        return value:get()
    end
    return value
end
local function list(array)
    local values={}
    local function append(value)
        values[#values+1]=unwrap(value)
        assert(#values<=256,'Unexpected map effect array size')
    end
    if type(array)=='table' and type(array.ForEach)~='function' then
        for _,value in ipairs(array) do append(value) end
    else array:ForEach(function(_,value) append(value) end) end
    return values
end
local checked={}
local function signature(name,expected)
    if checked[name] then return end
    local fields={}
    native((name:match('^Engine%.') and '' or 'mucha.')..name):ForEachProperty(function(p) fields[#fields+1]=p:GetFullName():match('^(%w+)') end)
    local kinds=table.concat(fields,',')
    local matches=kinds==expected
    if type(expected)=='table' then
        for _,allowed in ipairs(expected) do if kinds==allowed then matches=true end end
    end
    assert(matches,'Unsupported native encounter signature: '..name..' ('..kinds..')')
    checked[name]=true
end
local function remove_badge()
    if display and live(display.widget) then display:remove() end
    display,painted=nil,nil
end
local function hide_badge()
    -- A collapsed viewport widget still has a native owner, keeping its class
    -- alive through ordinary menus/events. Lua references alone do not do that.
    if not display then return end
    if not display:valid() then remove_badge();return end
    -- The viewport can restore visibility after a HUD refresh.
    if display.widget:GetVisibility()~=1 then display.widget:SetVisibility(1) end
end
local function restore()
    runtime.observed={}
    for key,owned in pairs(runtime.effects) do
        local parameter,effect=resolve(owned.parameter),resolve(owned.effect)
        if parameter and effect then
            local array=parameter.m_ContEffectList
            local keep,found={},false
            for _,present in ipairs(list(array)) do
                if same(present,effect) then found=true else keep[#keep+1]=present end
            end
            if found then
                -- Pinned UE4SS TArray writes are 1-based and extend on append.
                -- Rebuild only after snapshotting; preserve every foreign effect.
                array:Empty()
                for index,effect in ipairs(keep) do array[index]=effect end
            end
        end
        runtime.effects[key]=nil
    end
    runtime.applied=nil
end
local function suspend(reason,teardown)
    if runtime.disabled and next(runtime.effects) then
        log('Releasing owned effects; reason='..tostring(reason or 'context/error'))
    end
    restore()
    if teardown then remove_badge() else hide_badge() end
    if display then display.idle=nil end
    holdStart,held=nil,true
    runtime.inputPath=nil
    runtime.moveSeen=nil
end
local function release(reason) suspend(reason,true) end
local function walking_actor(map)
    -- InputMove supplies the actual controlled actor, including contexts where
    -- the map-library getter has not published a player. Transitions clear it.
    -- A Lua userdata reference does not keep an Unreal actor alive. Resolve a
    -- path anew instead of retaining an actor pointer across map/battle loads.
    if runtime.inputPath then
        local actor=StaticFindObject(runtime.inputPath)
        if live(actor) then return actor,'resolved native input owner' end
        runtime.inputPath=nil
    end
    return map:GetPlayerMapUnit(),'map library'
end
local function context(borrowed)
    local map=native('mucha.Default__CPP_BFL_Map')
    -- Boundary checks must precede touching any cached/resolved field actor.
    if map:IsDuringEncount() then return nil,'Encounter transition active',true end
    if native('mucha.Default__CPP_BFL_TalkEvent'):IsPlayingEvent() then return nil,'Story event active' end
    local actor=live(borrowed) and borrowed or walking_actor(map)
    if not live(actor) then return nil,'Walking player not ready (map getter/input owner unavailable)',true end
    if not actor:IsA(native('mucha.CPP_MapUnit_Playable')) then return nil,'Native player is not playable: '..actor:GetFullName() end
    if not actor:IsEnableUnitInput() then return nil,'Player input disabled' end
    if actor:IsPaused() then return nil,'Player paused' end
    if not actor.m_IsEnableMovement then return nil,'Player movement disabled' end
    local movement=actor:GetMapMovementMethod()
    if movement~=1 and movement~=3 and movement~=5 then return nil,'Movement method is not ground travel' end
    if actor:IsRidingRaft() then return nil,'Player riding raft' end
    local systems=native('Engine.Default__SubsystemBlueprintLibrary')
    local input=systems:GetWorldSubsystem(actor,native('mucha.CPP_InputManager'))
    local menu=systems:GetWorldSubsystem(actor,native('mucha.CPP_MainMenuSubsystem'))
    if not live(input) or not input:IsEnableInput() then return nil,'World input disabled or unavailable' end
    if not live(menu) then return nil,'Menu subsystem unavailable' end
    if menu:IsOpenMenu() or menu.bIsTransitioning then return nil,'Menu open or transitioning' end
    -- World-map/destination-list screens do not necessarily open MainMenu or
    -- pause the field actor. Only read our shortcut in native walking modes.
    -- Read parent contexts only: ordinary field contexts can have map-related
    -- children for the minimap, which must keep working normally.
    signature('CPP_InputManager:GetAllIMCStackList','ArrayProperty')
    local mappings=list(input:GetAllIMCStackList())
    if #mappings==0 then return nil,'No active walking input context' end
    for _,mapping in ipairs(mappings) do
        local mode=unwrap(mapping.parentMappingContext)
        -- eMuchaInputMappingType: MapUnit, MapUnitDash, UI_Common, UI_Field, UI_Key.
        if mode~=1 and mode~=2 and mode~=12 and mode~=14 and mode~=32 then
            return nil,'Non-walking input context: '..tostring(mode)
        end
    end
    return actor,systems
end
local function badge(actor)
    local controller=native('Engine.Default__GameplayStatics'):GetPlayerController(actor,0)
    if not live(controller) then remove_badge();return false end
    local world=actor:GetWorld()
    if not live(world) then remove_badge();return false end
    local worldAddress=world:GetAddress()
    if display and (not display:valid() or not same(display.controller,controller)
        or display.worldAddress~=worldAddress) then remove_badge() end
    if not display then
        local class=StaticFindObject('/Game/UI/Studio/WBP_StudioStatus.WBP_StudioStatus_C')
        if valid(class) and not live(class) then return false end
        display=create_status_hud(actor,{anchorX=0,anchorY=1,x=24,y=-24,isLive=hud_live})
        if display then
            display.worldAddress=worldAddress
            display.context=nil -- No borrowed field actor pointer survives this update.
        end
    end
    return display~=nil and display:valid()
end
-- Observe the field shortcut list without attaching anything to the game's
-- WidgetTree. Keep only the manager identity and panel indexes between ticks.
local function widget_root(widget)
    local tree=widget.WidgetTree
    if live(tree) then return tree.RootWidget end
end
local function find_shortcuts()
    local panel,user=native('UMG.PanelWidget'),native('UMG.UserWidget')
    local remaining=96
    local function search(node,path)
        if remaining<=0 or #path>12 or not hud_live(node) then return end
        remaining=remaining-1
        -- Match the field function list, not the separate quest side menu,
        -- minimap, or the contextual action prompt. No localized text reads.
        local name=node:GetFullName()
        local kind,instance=name:match('^(%S+) .*[%.:]([^%.:]+)$')
        local id=((kind or '')..' '..(instance or name)):lower():gsub('_','')
        if id:find('fieldfunctionlist',1,true) or id:find('fieldfunclist',1,true)
            or id:find('wbpfunctionlist',1,true) then
            return node:GetAddress()
        end
        -- Some layouts wrap the list in another field UserWidget. Do not
        -- search every unrelated widget's private tree (e.g. the minimap).
        if node:IsA(user) and (id:find('field',1,true) or id:find('layout',1,true)) then
            path[#path+1]='root'
            local found=search(widget_root(node),path)
            if not found then path[#path]=nil end
            return found
        end
        if not node:IsA(panel) then return end
        for i=0,math.min(node:GetChildrenCount(),remaining)-1 do
            if remaining<=0 then return end
            path[#path+1]=i
            local found=search(node:GetChildAt(i),path)
            if found then return found end
            path[#path]=nil
        end
    end
    for _,manager in ipairs(FindAllOf('CPP_FieldWidgetManager') or {}) do
        if hud_live(manager) and not manager:GetFullName():find('Default__',1,true) then
            local layout=manager.LayoutWidget
            if hud_live(layout) and same(layout:GetOwningPlayer(),display.controller) then
                local world=layout:GetWorld()
                local path={}
                local target=live(world) and world:GetAddress()==display.worldAddress and search(widget_root(layout),path)
                if target then
                    return {manager=identity(manager),layout=layout:GetAddress(),path=path,target=target}
                end
            end
        end
    end
end
local function opacity(node)
    local state=node:GetVisibility()
    if state==1 or state==2 then return 0 end -- Collapsed / Hidden
    return math.max(0,math.min(1,node:GetRenderOpacity()))
end
-- On some layouts the list itself stays visible while the rows fade.
-- Follow short chains of panels and the brightest immediate row. Avoid
-- walking arbitrary nested widget trees or retaining any row pointers.
local function content_opacity(root,panel)
    local alpha=opacity(root)
    for _=1,3 do
        if alpha<=0 or not root:IsA(panel) then break end
        local count=root:GetChildrenCount()
        if count<1 or count>8 then break end
        if count==1 then
            root=root:GetChildAt(0)
            if not hud_live(root) then return 0 end
            alpha=alpha*opacity(root)
        else
            local brightest=0
            for i=0,count-1 do
                local row=root:GetChildAt(i)
                if hud_live(row) then brightest=math.max(brightest,opacity(row)) end
                if brightest>=1 then break end
            end
            return alpha*brightest
        end
    end
    return alpha
end
local function shortcut_opacity(now)
    local guide=display.guide
    if not guide then
        if display.nextScan and now<display.nextScan and display.nextScan-now<=3 then return end
        display.nextScan=now+3
        guide=find_shortcuts()
        if not guide then return end
        display.guide=guide
    end
    local manager=resolve(guide.manager)
    if not hud_live(manager) then return end
    local layout=manager.LayoutWidget
    if not hud_live(layout) or layout:GetAddress()~=guide.layout then
        return
    end
    local alpha=opacity(layout)
    local node=widget_root(layout)
    local panel,user=native('UMG.PanelWidget'),native('UMG.UserWidget')
    for _,index in ipairs(guide.path) do
        if not hud_live(node) then return end
        alpha=alpha*opacity(node)
        if index=='root' then
            if not node:IsA(user) then return end
            node=widget_root(node)
        else
            if not node:IsA(panel) or index>=node:GetChildrenCount() then return end
            node=node:GetChildAt(index)
        end
    end
    if not hud_live(node) or node:GetAddress()~=guide.target then return end
    alpha=alpha*opacity(node)
    if node:IsA(user) then
        local root=widget_root(node)
        if hud_live(root) then alpha=alpha*content_opacity(root,panel) end
    end
    return alpha
end
local function position(actor)
    signature('Engine.Actor:K2_GetActorLocation','StructProperty')
    local location=actor:K2_GetActorLocation()
    local x,y=unwrap(location.X),unwrap(location.Y)
    assert(type(x)=='number' and type(y)=='number','Missing field coordinates')
    return x,y
end
local function paint(actor,now)
    -- A discovered list is not proof that the shortcuts are on screen.
    -- Always check travel on the existing HUD timer, never per InputMove.
    local moved=runtime.moveSeen
    runtime.moveSeen=nil
    local located,x,y=pcall(position,actor)
    if not located then
        x,y=nil,nil
        if not runtime.warned then
            log('Field position unavailable, using movement input for the status delay')
            runtime.warned=true
        end
    end
    local idle=display.idle
    local address=actor:GetAddress()
    if not idle or idle.actor~=address or now<idle.last or (idle.x~=nil)~=located then
        idle={actor=address,x=x,y=y,since=now}
        display.idle=idle
    end
    idle.last=now
    if located then
        -- A neutral movement callback is not travel. Keep the last significant
        -- position so slow steps accumulate but subpixel jitter does not.
        moved=math.abs(x-idle.x)+math.abs(y-idle.y)>.5
    end
    if moved then
        idle.since,idle.x,idle.y,idle.revealed=now,x,y,nil
    end
    local ok,alpha=pcall(shortcut_opacity,now)
    if not ok or alpha==nil then
        display.guide=nil
        idle.hidden=nil
        alpha=1
        if not runtime.reportedIdle then
            log('Field shortcut list unavailable, using the idle delay')
            runtime.reportedIdle=true
        end
    else
        if not runtime.reportedGuide then
            log('Status follows field shortcut fades and hides during travel')
            runtime.reportedGuide=true
        end
        -- Follow a genuine reveal immediately after stopping. If the panel
        -- never hides, allow three seconds at rest before showing the label.
        if alpha<=0 then
            idle.hidden=display.guide.target
            idle.revealed=nil
        else
            if not moved and idle.hidden==display.guide.target then idle.revealed=true end
            idle.hidden=nil
        end
    end
    if alpha<=0 or moved or (not idle.revealed and now-idle.since<3) then
        hide_badge()
        return
    end
    display:show()
    if painted~=runtime.disabled then
        display:set('Random encounters: '..(runtime.disabled and 'OFF' or 'ON')..'   F7 / Hold LT+RT (L2+R2)')
        painted=runtime.disabled
    end
    if alpha<1 then display.widget:SetRenderOpacity(alpha) end
end
local function toggle()
    runtime.disabled=not runtime.disabled
    log('Random encounters: '..(runtime.disabled and 'OFF' or 'ON (normal game rules)'))
end
local function native_effect_row(actor)
    -- This reflected enum has an unsigned byte underlying type. Both native
    -- reflection representations carry that same SDK-declared parameter.
    signature('CPP_InputManager:GetDataTable',{'EnumProperty,ObjectProperty','ByteProperty,ObjectProperty'})
    local systems=native('Engine.Default__SubsystemBlueprintLibrary')
    local input=systems:GetWorldSubsystem(actor,native('mucha.CPP_InputManager'))
    assert(live(input),'Input manager unavailable for native effect lookup')
    local source=input:GetDataTable(29) -- eDataTableType.SkillEffectData
    assert(live(source) and source:IsA(native('Engine.DataTable')),'Native skill effect table unavailable')
    local schema=source:GetRowStruct()
    assert(valid(schema) and schema:GetFullName()=='ScriptStruct /Script/mucha.SKILL_EFFECT_DATA',
        'Unsupported native skill effect row schema')
    -- Captured full-game row name, independent of UI language. FindRow returns
    -- UScriptStruct userdata referencing engine-owned memory. Never turn it
    -- into a Lua table: this loader corrupts the stack marshalling nested arrays.
    local row=source:FindRow('エンカウント率なし')
    assert(valid(row) and type(row.type)=='function' and row:type()=='UScriptStruct',
        'Native Dragon Seal row unavailable')
    return row,source
end
local function zero_ratio(effect)
    local entry=effect:GetEffectData()
    return entry.EffectType==192 and list(entry.ParamList)[1]==0
end
local function apply(actor,audit)
    signature('CPP_BFL_Map:GetMapUnitParameter','IntProperty,ObjectProperty')
    local map=native('mucha.Default__CPP_BFL_Map')
    -- Keep the borrowed native row local to an actual creation. A steady walk
    -- needs neither a table lookup nor another nested struct/array conversion.
    local data,source,skill
    local function creation_source()
        if data then return end
        signature('CPP_BFL_Skill:CreateContEffect','ObjectProperty,ObjectProperty,StructProperty,IntProperty,BoolProperty,BoolProperty,ObjectProperty')
        data,source=native_effect_row(actor)
        local parameters=list(data.ParamList)
        assert(data.ID==71000 and data.EffectType==192 and parameters[1]==0,
            'The native Dragon Seal effect changed; encounter control was not applied'..
            ' (ID='..tostring(data.ID)..'; type='..tostring(data.EffectType)..
            '; ratio='..tostring(parameters[1])..')')
        skill=native('mucha.Default__CPP_BFL_Skill')
    end
    local seen,count={},0
    for id=1001,1008 do
        local parameter=map:GetMapUnitParameter(id)
        if live(parameter) then
            local key=parameter:GetFullName();seen[key]=true;count=count+1
            local address=parameter:GetAddress();local cached=runtime.observed[id]
            local known=cached and cached.parameterName==key and cached.parameterAddress==address
            -- The class of the same live native object cannot change. Validate
            -- new identities immediately and repeat the class checks in audits.
            if audit or not known then
                assert(parameter:IsA(native('mucha.CPP_UnitParameter')) and
                    not parameter:IsA(native('mucha.CPP_BtlUnitParameter')),'Expected a native map parameter')
            end
            local array=parameter.m_ContEffectList
            local total=array:GetArrayNum()
            assert(total>=0 and total<=256,'Unexpected map effect array size')
            local owned=runtime.effects[key]
            local zeroEffect,zeroIndex,cacheHit
            -- The pinned loader extends arrays even on an out-of-range read.
            -- Check bounds first, then resolve only the current in-array object.
            -- Cache scalar identities/indexes, never a borrowed native pointer.
            if not audit and known and cached.index>=1 and cached.index<=total then
                local effect=unwrap(array[cached.index])
                if live(effect) and effect:GetAddress()==cached.effect.address and
                    effect:GetFullName()==cached.effectName then
                    local ours=owned and owned.effect.address==cached.effect.address and
                        owned.effect.path==cached.effect.path
                    -- Our factory-created row is fixed at zero. An external
                    -- effect can change in place, so re-read that one effect.
                    if ours or zero_ratio(effect) then
                        zeroEffect=effect;zeroIndex=cached.index;cacheHit=true
                    end
                end
            end
            if not zeroEffect then
                local current=list(array);local ownedEffect=owned and resolve(owned.effect)
                local found=false
                for index,effect in ipairs(current) do
                    assert(live(effect),'Invalid or retiring native map effect')
                    if same(effect,ownedEffect) then
                        found=true;zeroEffect=effect;zeroIndex=index
                    end
                end
                if owned and not found then runtime.effects[key]=nil end
                -- The timer still audits the whole list. When our effect is
                -- present, do not marshal unrelated native effect data at all.
                if not zeroEffect then
                    for index,effect in ipairs(current) do
                        if zero_ratio(effect) then zeroEffect=effect;zeroIndex=index;break end
                    end
                end
            end
            if not zeroEffect then
                creation_source()
                -- Use the game's effect factory and the actual native passive
                -- source (1052). This never equips or learns the passive.
                if not runtime.nativeFactoryEntered then
                    log('Creating Dragon Seal from native row; table='..source:GetFullName()..'; target='..key)
                    runtime.nativeFactoryEntered=true
                end
                local effect=skill:CreateContEffect(parameter,parameter,data,1052,true,false)
                assert(live(effect),'Native Dragon Seal effect could not be created')
                runtime.effects[key]={parameter=identity(parameter),effect=identity(effect)}
                assert(effect:IsA(native('mucha.CPP_ContFxEncountRatio')) and
                    same(effect:GetTargetUnitParameter(),parameter),'Native Dragon Seal target did not bind')
                for index,present in ipairs(list(array)) do
                    if same(present,effect) then zeroIndex=index;break end
                end
                if not zeroIndex then zeroIndex=array:GetArrayNum()+1;array[zeroIndex]=effect end
                zeroEffect=effect
                if not runtime.nativeFactoryVerified then
                    log('Native Dragon Seal created and attached to '..key)
                    runtime.nativeFactoryVerified=true
                end
            end
            if not cacheHit then
                runtime.observed[id]={parameterName=key,parameterAddress=address,
                    effect=identity(zeroEffect),effectName=zeroEffect:GetFullName(),index=zeroIndex}
            end
        else
            runtime.observed[id]=nil
        end
    end
    assert(count>0,'No native map party parameters are ready')
    -- A party-cache replacement can leave an older parameter alive. Remove only
    -- our effect there, without touching the new cache or equipped Dragon Seal.
    local active=runtime.effects;local stale={}
    for key,owned in pairs(active) do if not seen[key] then stale[key]=owned;active[key]=nil end end
    if next(stale) then runtime.effects=stale;restore();runtime.effects=active end
    if runtime.applied~=count then log('Native Dragon Seal active on '..count..' map characters');runtime.applied=count end
end
runtime.snapshot=function(reason)
    log('Diagnostic '..tostring(reason)..'; requested OFF='..tostring(runtime.disabled)..'; last error='..tostring(lastError))
    for target,owned in pairs(runtime.effects) do
        local effect=resolve(owned.effect)
        log('Owned target='..target..'; effect='..(effect and effect:GetFullName() or 'invalid'))
    end
    local map=native('mucha.Default__CPP_BFL_Map');local actor,source=walking_actor(map)
    if live(actor) then
        log('Actor='..actor:GetFullName()..'; source='..source..'; walking method='..tostring(actor:GetMapMovementMethod())..
            '; override='..tostring(actor.m_OverwriteEncountRatio)..'; threshold='..tostring(actor.m_EncountThresholdDistance))
    end
    signature('CPP_BFL_Unit:GetPlayableUnitParameterObj','IntProperty,ObjectProperty')
    local units=native('mucha.Default__CPP_BFL_Unit')
    for id=1001,1008 do
        -- Compare the map cache with the ordinary playable-parameter getter.
        -- Read only; never attach an effect to a diagnostic/temporary object.
        local cached=map:GetMapUnitParameter(id)
        for _,source in ipairs(live(cached) and {'map','playable'} or {}) do
            local parameter
            if source=='map' then parameter=cached else parameter=units:GetPlayableUnitParameterObj(id) end
            if live(parameter) then
                local effects=list(parameter.m_ContEffectList);local seals={}
                for _,effect in ipairs(effects) do
                    if live(effect) then
                        local data=effect:GetEffectData()
                        if data.EffectType==192 then
                            seals[#seals+1]=tostring(data.ID)..':'..tostring(list(data.ParamList)[1])
                        end
                    end
                end
                log('Unit='..id..'; source='..source..'; object='..parameter:GetFullName()..
                    '; effects='..#effects..'; encounter effects='..table.concat(seals,','))
            end
        end
    end
end
local function diagnostic(reason)
    local ok,message=pcall(runtime.snapshot,reason)
    if not ok then log('Diagnostic unavailable: '..tostring(message)) end
end
local function update(keypress)
    local actor,systems,teardown=context()
    if not actor then
        if keypress then log('Toggle ignored outside free-walking context: '..tostring(systems)) end
        suspend('walking context unavailable',teardown);return
    end
    -- A collapsed widget is ready. A missing widget still blocks the toggle.
    if not badge(actor) then
        restore();assert(false,'Waiting for field HUD canvas; encounter control remains unchanged')
    end
    local previous=runtime.disabled
    local gameplay=native('Engine.Default__GameplayStatics')
    local controller=gameplay:GetPlayerController(actor,0)
    local now=gameplay:GetRealTimeSeconds(actor)
    if live(controller) then
        signature('Engine.PlayerController:IsInputKeyDown','StructProperty,BoolProperty')
        -- Observe digital trigger buttons; never query axes or send/consume
        -- native input. Map navigation and single/all targeting own those axes.
        local left=controller:IsInputKeyDown({KeyName=FName('Gamepad_LeftTrigger')})
        local right=controller:IsInputKeyDown({KeyName=FName('Gamepad_RightTrigger')})
        if left and right then
            if not holdStart or now<holdStart then holdStart=now end
            if not held and now-holdStart>=1 then held=true;toggle() end
        else
            holdStart=nil
            if not left and not right then held=false end
        end
    else holdStart,held=nil,true end
    if keypress then toggle() end
    if runtime.disabled then apply(actor,true) else restore();runtime.applied=nil end
    paint(actor,now)
    if previous~=runtime.disabled then diagnostic('after toggle') end
end
local function guarded(keypress)
    local ok,message=pcall(update,keypress)
    if not ok then
        pcall(release)
        message=tostring(message)
        if lastError~=message then log(message) end
        lastError=message
    else lastError=nil end
    return false
end
runtime.tick=function() return guarded(false) end
runtime.key_action=function() guarded(true) end
runtime.key=function() ExecuteInGameThread(runtime.key_action) end
-- Root every callback: this loader can collect otherwise anonymous closures.
RegisterKeyBind(Key.F7,runtime.key)
-- Refresh map-parameter effects before walking after a party/cache change.
-- Never cancel Encount or change a movement threshold.
runtime.move=function(owner)
    local ok,message=pcall(function()
        local actor=owner and owner:get()
        if live(actor) and actor:IsA(native('mucha.CPP_MapUnit_Playable')) then
            runtime.moveSeen=true -- Fallback only when field coordinates cannot be read.
            local name=actor:GetFullName()
            if runtime.lastInputName~=name then log('Native movement input owner: '..name);runtime.lastInputName=name end
            runtime.inputPath=name:match('^[^ ]+ (.+)$') or name
        end
        if not runtime.disabled then return end
        actor=context(actor)
        if actor then apply(actor) else restore() end
    end)
    if not ok then
        pcall(restore);message=tostring(message)
        if lastError~=message then log('Movement guard: '..message) end
        lastError=message
    end
end
-- Share this hook with learned rewards even when random encounters are ON.
local migration=_G.FFRStudioMRMigration
runtime.move_post=migration and migration.move_post or function() end
RegisterHook('/Script/mucha.CPP_MapUnit_Playable:InputMove',runtime.move,runtime.move_post)
-- InputInteract also fires when no interaction happens. Releasing there caused
-- effects and HUDs to be recreated on the next movement frame (83 times in the
-- returned capture). Native event/battle/map entry supplies the real boundary.
for _,path in ipairs({'/Script/mucha.CPP_BFL_TalkEvent:PlayEvent','/Script/mucha.CPP_MapTransitionTrigger:ExecuteTransition',
    '/Script/mucha.CPP_MapManager:Encount'}) do
    if valid(StaticFindObject(path)) then
        local callback=function(_,_,eventBattle)
            if path=='/Script/mucha.CPP_MapManager:Encount' and runtime.disabled then
                local ok,value=pcall(function() return eventBattle:get() end)
                log('Native battle entry while OFF; event battle='..(ok and tostring(value) or 'unavailable'))
                diagnostic('before native battle entry releases owned effects')
            end
            pcall(suspend,path,path~='/Script/mucha.CPP_BFL_TalkEvent:PlayEvent')
        end
        local post=function() end
        runtime.hooks[#runtime.hooks+1]={callback,post}
        RegisterHook(path,callback,post)
    end
end
local nativeLoop=false
if type(LoopInGameThreadWithDelay)=='function' then
    nativeLoop=pcall(LoopInGameThreadWithDelay,100,runtime.tick)
end
if not nativeLoop then
    -- Reuse a rooted callback even if an old queue request arrives late.
    -- Replacing a per-request closure could leave a native weak reference nil.
    runtime.queued=function() runtime.pending=nil;runtime.tick() end
    runtime.async=function()
        if runtime.pending then
            runtime.pending=runtime.pending+1
            if runtime.pending<20 then return false end
        end
        runtime.pending=0
        if not pcall(ExecuteInGameThread,runtime.queued) then runtime.pending=nil end
        return false
    end
    LoopAsync(100,runtime.async)
end
log('Ready: F7 or hold both triggers for 1 second on foot, chocobo or magitek armor. Encounters start ON each launch. Stable HUD lifecycle.')
