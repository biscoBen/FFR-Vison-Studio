-- Reconcile earned MR rewards in the active loaded save. No polling or file writes.
local config = require('config').mrRewardMigration
if not config or config.schema ~= 1 or type(config.rules) ~= 'table' or #config.rules == 0 then return end
local runtime = {callbacks={}, pending=true, running=false, queued=false}
_G.FFRStudioMRMigration = runtime
local function log(message) print('[FFR MR] ' .. message .. '\n') end
local function unwrap(value)
    if type(value)=='userdata' or (type(value)=='table' and type(value.get)=='function') then
        local ok, result=pcall(function() return value:get() end)
        if ok then return result end
    end
    return value
end
local function valid(value) return value and value:IsValid() end
local function each(list, maximum, visit)
    local count=0
    local function item(value)
        count=count+1
        assert(count<=maximum, 'native array exceeds migration bounds')
        visit(unwrap(value))
    end
    if type(list)=='table' and type(list.ForEach)~='function' then
        for _,value in ipairs(list) do item(value) end
    else list:ForEach(function(_,value) item(value) end) end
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
        if valid(candidate) then
            local current=candidate.m_pGameSaveData
            if valid(current) then
                assert(not data or address(data)==address(current), 'multiple active save-data managers')
                manager,data=candidate,current
            end
        end
    end)
    return manager,data
end
local function rank_reader()
    local fn=native('CPP_BFL_Vision:GetSynchroMasteryLevel')
    local owner=native('Default__CPP_BFL_Vision')
    assert(valid(fn) and valid(owner), 'native MR-level getter is unavailable')
    local fields, seen={},{}
    fn:ForEachProperty(function(property)
        local full=property:GetFullName()
        local kind=full:match('^(%S+)')
        local name=property:GetFName():ToString():lower():gsub('_','')
        if name=='returnvalue' then
            assert(kind=='IntProperty' or kind=='ByteProperty' or kind=='EnumProperty', 'unsupported MR-level return type')
            seen.result=true
        else
            local role
            if name:match('unitid$') then role='unit'
            elseif name:match('visionid$') then role='vision'
            elseif name=='worldcontextobject' or name=='worldcontext' then role='world' end
            assert(role and not seen[role], 'unsupported MR-level getter parameter: ' .. name)
            assert((role=='world' and kind=='ObjectProperty') or (role~='world' and kind=='IntProperty'),
                'unsupported MR-level getter parameter type')
            fields[#fields+1]=role;seen[role]=true
        end
    end)
    assert(seen.unit and seen.vision and seen.result, 'incomplete MR-level getter signature')
    return function(manager,unit,vision)
        local args={}
        for _,role in ipairs(fields) do args[#args+1]=role=='unit' and unit or role=='vision' and vision or manager end
        local rank=owner:GetSynchroMasteryLevel(table.unpack(args))
        if rank==-1 then return 0 end -- Native uninitialized/unmastered sentinel grants nothing.
        assert(type(rank)=='number' and rank%1==0 and rank>=0 and rank<=9, 'unsupported native MR level')
        return rank
    end
end
local function writer_probe()
    if runtime.writerChecked then return end
    -- Exercise this UE4SS version's nested struct/array writers on a transient
    -- data object before touching progress. This object is never installed in
    -- the game's save manager or written to disk.
    local class=native('CPP_MuchaGameSaveData')
    local transient=StaticFindObject('/Engine/Transient')
    assert(valid(class) and valid(transient), 'transient save-data writer check is unavailable')
    local probe=StaticConstructObject(class,transient)
    assert(valid(probe), 'could not check the save-data array writer')
    probe.unitParameterList={{UnitId=1001,passiveSkillIdList={1316,1333},equipSkillList={1316,-1}}}
    local row
    each(probe.unitParameterList,1,function(value) row=value end)
    assert(row and row.UnitId==1001 and equal(integers(row.passiveSkillIdList),{1316,1333}),
        'save-data array writer failed its isolated check')
    row.passiveSkillIdList={1364};row.equipSkillList={-1,-1}
    assert(equal(integers(row.passiveSkillIdList),{1364}) and equal(integers(row.equipSkillList),{-1,-1}),
        'save-data struct writer failed its isolated check')
    runtime.writerChecked=true
end
local function reconcile()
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
    local manager,data=current_save()
    if not data then return false end
    local rank=rank_reader()
    local visions={}
    each(data.visionList,2048,function(vision) visions[vision.ID]=true end)
    local changes,ids={},{}
    each(data.unitParameterList,64,function(unit)
        local id=unit.UnitId
        assert(type(id)=='number' and id%1==0, 'unsupported saved unit identity')
        -- Only the game's eight permanent party characters have this MR API.
        -- Guest/test/future unit records are left entirely alone.
        if id<1001 or id>1008 then return end
        assert(not ids[id], 'duplicate saved party unit identity')
        ids[id]=true
        local before=integers(unit.passiveSkillIdList)
        local equipment=integers(unit.equipSkillList)
        local after,equipped={table.unpack(before)},{table.unpack(equipment)}
        for _,rule in ipairs(config.rules) do
            if visions[rule.vision] and rank(manager,id,rule.vision)>=rule.rank then
                local found=false;local next_list={}
                for _,skill in ipairs(after) do
                    if skill==rule.new then found=true end
                    if not (rule.retire==1 and skill==rule.old) then next_list[#next_list+1]=skill end
                end
                if not found then next_list[#next_list+1]=rule.new end
                after=next_list
                if rule.retire==1 then
                    for i,skill in ipairs(equipped) do if skill==rule.old then equipped[i]=-1 end end
                end
            end
        end
        if not equal(before,after) or not equal(equipment,equipped) then
            changes[#changes+1]={unit=unit,id=id,before=before,after=after,equipment=equipment,equipped=equipped}
        end
    end)
    if #changes==0 then return true end
    writer_probe()
    local _,current=current_save()
    assert(valid(current) and address(current)==address(data), 'active save changed during MR reconciliation')
    for _,change in ipairs(changes) do
        assert(change.unit.UnitId==change.id and equal(integers(change.unit.passiveSkillIdList),change.before)
            and equal(integers(change.unit.equipSkillList),change.equipment), 'saved skills changed during MR reconciliation')
    end
    local written={}
    local ok,err=pcall(function()
        for _,change in ipairs(changes) do
            written[#written+1]=change
            if not equal(change.before,change.after) then change.unit.passiveSkillIdList=change.after end
            if not equal(change.equipment,change.equipped) then change.unit.equipSkillList=change.equipped end
            assert(equal(integers(change.unit.passiveSkillIdList),change.after)
                and equal(integers(change.unit.equipSkillList),change.equipped), 'learned-reward write did not verify')
        end
    end)
    if not ok then
        for i=#written,1,-1 do
            if not equal(written[i].before,written[i].after) then written[i].unit.passiveSkillIdList=written[i].before end
            if not equal(written[i].equipment,written[i].equipped) then written[i].unit.equipSkillList=written[i].equipment end
        end
        error(err)
    end
    log('Updated learned MR rewards for ' .. #changes .. ' character(s); mastery points preserved.')
    return true
end
local function run()
    if not runtime.pending or runtime.running then return end
    runtime.running=true
    local ok,result=pcall(reconcile)
    runtime.running=false
    if ok then runtime.pending=not result
    else
        runtime.pending=false -- Retry on another load, never spam a menu getter.
        log('Learned-reward update was not applied: ' .. tostring(result))
    end
end
local function request()
    if not runtime.pending or runtime.running then return end
    if runtime.queued then return end
    runtime.queued=true
    ExecuteInGameThread(function() runtime.queued=false;run() end)
end
local function loaded() runtime.pending=true;request() end
local function hook(path,pre,post)
    runtime.callbacks[#runtime.callbacks+1]=pre
    runtime.callbacks[#runtime.callbacks+1]=post
    local ok,err=pcall(RegisterHook,path,pre,post)
    if not ok then log('Could not register MR reconciliation: ' .. tostring(err)) end
end
hook('/Script/mucha.CPP_BFL_SaveData:ApplySaveGameData',function() end,loaded)
-- Fallback before the owned-passive menu reads its list; also covers attaching
-- the mod after a save has already loaded. The body runs once per loaded save.
hook('/Script/mucha.CPP_BFL_SaveDataUnit:GetMasterPassiveSkillList',request,function() end)
runtime.callbacks[#runtime.callbacks+1]=loaded
if type(RegisterLoadMapPostHook)=='function' then
    -- Save application may precede the new world's setup, and native callers
    -- can bypass UFunction hooks. Retry once after travel, never per frame.
    local ok,err=pcall(RegisterLoadMapPostHook,loaded)
    if not ok then log('Could not register the MR load-map fallback: ' .. tostring(err)) end
end
loaded()
