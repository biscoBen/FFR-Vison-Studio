-- Reconcile earned MR rewards in the active loaded save. No polling or file writes.
local config = require('config').mrRewardMigration
if not config or config.schema ~= 2 or type(config.rules) ~= 'table' or #config.rules == 0 then return end
local runtime = {callbacks={}, queued={}, pending=true, generation=0}
_G.FFRStudioMRMigration = runtime
local function log(message) print('[FFR MR] ' .. message .. '\n') end
local function valid(value) return value and value:IsValid() end
local function live(value) return valid(value) and not value:HasAnyFlags(0x18000) end
local function each(list, maximum, visit)
    -- Indexed reads return the value directly. UE4SS grows a TArray even on
    -- an out-of-range read, so inspect its size before accessing any index.
    local count=#list
    assert(count>=0 and count<=maximum, 'native array exceeds migration bounds')
    for index=1,count do visit(list[index]) end
end
local function integers(list)
    local result={}
    each(list,2048,function(value)
        assert(type(value)=='number' and value%1==0 and value>=-1 and value<=2147483647,
            'unsupported learned/equipped skill array')
        result[#result+1]=value
    end)
    return result
end
local function equal(a,b)
    if #a~=#b then return false end
    for i,v in ipairs(a) do if b[i]~=v then return false end end
    return true
end
local function native(path) return StaticFindObject('/Script/mucha.' .. path) end
local function address(object) return object:GetAddress() end
local function current_save()
    local manager, data
    each(FindAllOf('CPP_MuchaSaveDataManager') or {},16,function(candidate)
        if live(candidate) then
            local current=candidate.m_pGameSaveData
            if live(current) then
                assert(not data or address(data)==address(current), 'multiple active save-data managers')
                manager,data=candidate,current
            end
        end
    end)
    return manager,data
end
local function owned_visions()
    local fn=native('CPP_BFL_Vision:HasVision')
    local owner=native('Default__CPP_BFL_Vision')
    assert(valid(fn) and valid(owner), 'native vision ownership check unavailable')
    local fields={}
    fn:ForEachProperty(function(property)
        fields[#fields+1]=property:GetFullName():match('^(%S+)') .. ':' .. property:GetFName():ToString():lower()
    end)
    assert(#fields==2 and fields[1]=='IntProperty:id' and fields[2]=='BoolProperty:returnvalue',
        'unsupported native vision ownership signature')
    -- Never traverse the nested save vision records or query ranks for IDs
    -- the current player does not own.
    local owned={}
    local function check(id)
        if owned[id]==nil then
            local found=owner:HasVision(id)
            assert(type(found)=='boolean', 'unknown native vision ownership')
            owned[id]=found
        end
        return owned[id]
    end
    local any=false
    for _,rule in ipairs(config.rules) do
        if check(rule.vision) then
            any=true
            if rule.retire==1 then
                for _,source in ipairs(config.speedSources) do check(source.vision) end
            end
        end
    end
    if any then return owned end
end
local function rank_reader()
    local fn=native('CPP_BFL_Vision:GetSynchroMasteryLevel')
    local owner=native('Default__CPP_BFL_Vision')
    assert(valid(fn) and valid(owner), 'native MR-level getter is unavailable')
    local fields, seen, signature={},{},{}
    fn:ForEachProperty(function(property)
        local full=property:GetFullName()
        local kind=full:match('^(%S+)')
        local name=property:GetFName():ToString():lower():gsub('_','')
        signature[#signature+1]={name=name,kind=kind}
    end)
    -- The shipped static getter is (int32 ID, int32 UnitId) -> int32.
    -- Only this full signature identifies a bare ID as the vision.
    local native_id=#signature==3 and signature[1].name=='id' and signature[2].name=='unitid'
        and signature[3].name=='returnvalue' and signature[3].kind=='IntProperty'
    for i,property in ipairs(signature) do
        local kind,name=property.kind,property.name
        if name=='returnvalue' then
            assert(not seen.result and (kind=='IntProperty' or kind=='ByteProperty' or kind=='EnumProperty'),
                'unsupported MR-level return type')
            seen.result=true
        else
            local role
            if name:match('unitid$') then role='unit'
            elseif name:match('visionid$') or (native_id and i==1) then role='vision'
            elseif name=='worldcontextobject' or name=='worldcontext' then role='world' end
            assert(role and not seen[role], 'unsupported MR-level getter parameter: ' .. name)
            assert((role=='world' and kind=='ObjectProperty') or (role~='world' and kind=='IntProperty'),
                'unsupported MR-level getter parameter type')
            fields[#fields+1]=role;seen[role]=true
        end
    end
    assert(seen.unit and seen.vision and seen.result, 'incomplete MR-level getter signature')
    return function(manager,unit,vision)
        local args={}
        for _,role in ipairs(fields) do args[#args+1]=role=='unit' and unit or role=='vision' and vision or manager end
        local rank=owner:GetSynchroMasteryLevel(table.unpack(args))
        if rank==-1 then return -1 end -- Native uninitialized/unmastered sentinel grants nothing.
        assert(type(rank)=='number' and rank%1==0 and rank>=0 and rank<=9, 'unsupported native MR level')
        return rank
    end
end
local function party_rows(data)
    local rows={}
    each(data.unitParameterList,64,function(unit)
        local id=unit.UnitId
        assert(type(id)=='number' and id%1==0, 'unsupported saved unit identity')
        -- The MR getter only accepts permanent party characters.
        if id<1001 or id>1008 then return end
        -- The save can contain placeholders before recruitment, and absent
        -- party members can return later. Wait for a load where they are usable.
        if unit.JoinStatus~=0 or unit.IsUsable~=true then return end
        assert(not rows[id], 'duplicate saved party unit identity')
        rows[id]=unit
    end)
    return rows
end
local function matches(row,learned,equipment)
    return row and equal(integers(row.passiveSkillIdList),learned)
        and equal(integers(row.equipSkillList),equipment)
end
local function write_ids(list,before,after)
    -- Only integer elements of the two verified lists are writable. Never
    -- construct a save object or assign a Lua table to a nested struct field.
    assert(#after<=2048 and equal(integers(list),before), 'skill list changed before writing')
    if #after<#before then
        -- Wind already learned: removing redundant Speed may shorten the
        -- learned list. This loader has no RemoveAt. Refill from the snapshot.
        list:Empty()
        assert(#list==0, 'skill list did not clear')
        before={}
    end
    for i,id in ipairs(after) do
        if before[i]~=id then
            assert(i<=#list+1, 'noncontiguous skill write')
            list[i]=id
            assert(i<=#list and list[i]==id, 'learned-reward write did not verify')
        end
    end
end
local function apply_changes(saveAddress,changes,generation)
    local function read_party()
        local _,current=current_save()
        assert(generation==runtime.generation and live(current) and address(current)==saveAddress, 'active save changed during MR reconciliation')
        return party_rows(current)
    end
    local rows=read_party()
    for _,change in ipairs(changes) do
        assert(matches(rows[change.id],change.before,change.equipment), 'saved skills changed during MR reconciliation')
    end
    local written={}
    local function assign(id,key,before,after)
        if equal(before,after) then return end
        written[#written+1]={id=id,key=key,before=before}
        write_ids(rows[id][key],before,after)
    end
    local ok,err=pcall(function()
        for _,change in ipairs(changes) do
            assign(change.id,'passiveSkillIdList',change.before,change.after)
            assign(change.id,'equipSkillList',change.equipment,change.equipped)
        end
        local saved=read_party()
        for _,change in ipairs(changes) do
            assert(matches(saved[change.id],change.after,change.equipped), 'learned-reward write did not verify')
        end
    end)
    if ok then return end
    -- One failed setter must not prevent restoration of the other fields.
    local restored=pcall(function()
        local saved=read_party()
        for i=#written,1,-1 do
            local w=written[i]
            pcall(function()
                local row=saved[w.id]
                local list=row[w.key]
                local current=integers(list)
                if not equal(current,w.before) then write_ids(list,current,w.before) end
            end)
        end
        saved=read_party()
        for _,change in ipairs(changes) do
            assert(matches(saved[change.id],change.before,change.equipment))
        end
    end)
    if not restored then log('WARNING: rollback could not be verified. Reload without saving.') end
    error(err)
end
local function reconcile(generation)
    assert(#config.rules<=2, 'unsupported learned-reward migration policy')
    local configured={}
    for _,rule in ipairs(config.rules) do
        assert(type(rule.vision)=='number' and rule.vision%1==0 and rule.vision>0 and not configured[rule.vision],
            'unsupported migration vision identity')
        configured[rule.vision]=true
        assert((rule.old==1316 and rule.new==1364 and rule.rank==5 and rule.retire==1)
            or (rule.old==1333 and rule.new==1346 and rule.rank==9 and rule.retire==0),
            'unsupported learned-reward replacement')
    end
    assert(type(config.speedSources)=='table', 'missing verified Speed reward sources')
    for _,source in ipairs(config.speedSources) do
        assert(type(source.vision)=='number' and source.vision%1==0 and source.vision>0
            and type(source.rank)=='number' and source.rank%1==0 and source.rank>=0 and source.rank<=9,
            'unsupported Speed reward source')
    end
    local manager,data=current_save()
    assert(data, 'no active save after walking input')
    local saveAddress=address(data)
    -- Do not keep native row wrappers across calls into the vision library.
    local snapshots={}
    for id,row in pairs(party_rows(data)) do
        snapshots[id]={learned=integers(row.passiveSkillIdList),equipment=integers(row.equipSkillList)}
    end
    if not next(snapshots) then return end
    local visions=owned_visions()
    if not visions then return end
    local rank=rank_reader()
    local function earned_speed(id)
        for _,source in ipairs(config.speedSources) do
            if visions[source.vision] and rank(manager,id,source.vision)>=source.rank then return true end
        end
        return false
    end
    local changes={}
    for id=1001,1008 do
        local unit=snapshots[id]
        if unit then
            local before,equipment=unit.learned,unit.equipment
            local after,equipped={table.unpack(before)},{table.unpack(equipment)}
            for _,rule in ipairs(config.rules) do
                if visions[rule.vision] and rank(manager,id,rule.vision)>=rule.rank then
                    local retire=rule.retire==1 and not earned_speed(id)
                    local found=false;local next_list={}
                    for _,skill in ipairs(after) do
                        if skill==rule.new then found=true end
                        if not (retire and skill==rule.old) then next_list[#next_list+1]=skill end
                    end
                    if not found then next_list[#next_list+1]=rule.new end
                    after=next_list
                    if retire then
                        for i,skill in ipairs(equipped) do if skill==rule.old then equipped[i]=-1 end end
                    end
                end
            end
            if not equal(before,after) or not equal(equipment,equipped) then
                changes[#changes+1]={id=id,before=before,after=after,equipment=equipment,equipped=equipped}
            end
        end
    end
    if #changes==0 then return end
    for _,change in ipairs(changes) do
        assert(#change.after<=2048, 'learned rewards exceed native migration bounds')
    end
    log('Verified ranks, updating ' .. #changes .. ' party member(s).')
    apply_changes(saveAddress,changes,generation)
    log('Updated learned MR rewards for ' .. #changes .. ' character(s); mastery points preserved.')
end

-- A non-nil game save exists during title setup. Neither a load event nor a
-- passive-menu query proves the world is ready. Wait for a live controllable
-- field actor, then re-resolve it on the game thread without retaining pointers.
local function arm()
    runtime.generation=runtime.generation+1
    runtime.pending=true
end
local function walking(path,pointer)
    local map=native('Default__CPP_BFL_Map')
    local talk=native('Default__CPP_BFL_TalkEvent')
    if not valid(map) or map:IsDuringEncount() or not valid(talk) or talk:IsPlayingEvent() then return false end
    local actor=StaticFindObject(path)
    if not live(actor) or address(actor)~=pointer or not actor:IsA(native('CPP_MapUnit_Playable'))
        or not actor:IsEnableUnitInput() or actor:IsPaused() or not actor.m_IsEnableMovement then return false end
    local systems=StaticFindObject('/Script/Engine.Default__SubsystemBlueprintLibrary')
    if not valid(systems) then return false end
    local input=systems:GetWorldSubsystem(actor,native('CPP_InputManager'))
    local menu=systems:GetWorldSubsystem(actor,native('CPP_MainMenuSubsystem'))
    return live(input) and input:IsEnableInput() and live(menu) and not menu:IsOpenMenu() and not menu.bIsTransitioning
end
local function failure(generation,err)
    if generation~=runtime.generation then return end
    runtime.pending=false -- Retry on a new load, never on each input frame.
    log('Learned-reward update was not applied: ' .. tostring(err))
end
local function queue_move(owner,generation)
    local actor=owner and owner:get()
    if not live(actor) then return end
    local path=actor:GetFullName():match('^[^ ]+ (.+)$')
    if not path then return end
    local pointer=address(actor)
    local function run()
        runtime.queued[generation]=nil
        if generation~=runtime.generation then return end
        local ok,err=pcall(function()
            if not walking(path,pointer) or generation~=runtime.generation then return end
            runtime.pending=false
            log('Field control confirmed, checking learned rewards.')
            reconcile(generation)
        end)
        if not ok then failure(generation,err) end
    end
    -- The loader can hold a weak callback reference. Even cancelled work
    -- must stay rooted until dispatch. It cannot drain a newer request.
    runtime.queued[generation]=run
    local ok,err=pcall(ExecuteInGameThread,run)
    if not ok then runtime.queued[generation]=nil;error(err) end
end
runtime.move_post=function(owner)
    local generation=runtime.generation
    if not runtime.pending or runtime.queued[generation] or runtime.loading or runtime.applying then return end
    local ok,err=pcall(queue_move,owner,generation)
    if not ok then failure(generation,err) end
end
local function hook(path,pre,post)
    runtime.callbacks[#runtime.callbacks+1]=pre
    runtime.callbacks[#runtime.callbacks+1]=post
    local ok,err=pcall(RegisterHook,path,pre,post)
    if not ok then log('Could not register MR reconciliation: ' .. tostring(err)) end
end
hook('/Script/mucha.CPP_BFL_SaveData:ApplySaveGameData',
    function() runtime.applying=true;arm() end,
    function() runtime.applying=false;arm() end)
if require('config').encounterToggle~=1 then
    hook('/Script/mucha.CPP_MapUnit_Playable:InputMove',function() end,runtime.move_post)
end
runtime.load_pre=function() runtime.loading=true;arm() end
runtime.load_post=function() runtime.loading=false;arm() end
if type(RegisterLoadMapPostHook)=='function' then
    local ok,err=pcall(RegisterLoadMapPostHook,runtime.load_post)
    if ok and type(RegisterLoadMapPreHook)=='function' then
        ok,err=pcall(RegisterLoadMapPreHook,runtime.load_pre)
    end
    if not ok then log('Could not register MR map guard: ' .. tostring(err)) end
end
log('Waiting for field control before checking learned rewards.')
