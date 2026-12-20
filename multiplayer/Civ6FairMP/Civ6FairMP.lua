-- Civ6 Fair MP Advisor. Pure UI reader: no requests, remote commands or save state.
-- JSON encoder, own empire and unit detection adapted from civ6-fair-mcp 0.4.3.
local array_marker = {}
local function array(value)
    return setmetatable(value or {}, array_marker)
end
local function quote(value)
    return '"' .. value:gsub('[%z\1-\31\\"]', function(c)
        if c == '"' then return '\\"' end
        if c == '\\' then return '\\\\' end
        return string.format('\\u%04x', string.byte(c))
    end) .. '"'
end
local function encode(value, seen, depth)
    if depth > 16 then error('unavailable') end
    local kind = type(value)
    if kind == 'nil' then return 'null' end
    if kind == 'boolean' then return value and 'true' or 'false' end
    if kind == 'number' then
        if value ~= value or value == math.huge or value == -math.huge then
            error('unavailable')
        end
        return tostring(value)
    end
    if kind == 'string' then return quote(value) end
    if kind ~= 'table' or seen[value] then error('unavailable') end
    seen[value] = true
    local pieces = {}
    if getmetatable(value) == array_marker then
        local length = #value
        for key in pairs(value) do
            if type(key) ~= 'number' or key % 1 ~= 0 or key < 1 or key > length then
                error('unavailable')
            end
        end
        for index = 1, length do
            pieces[#pieces + 1] = encode(value[index], seen, depth + 1)
        end
        seen[value] = nil
        return '[' .. table.concat(pieces, ',') .. ']'
    end
    for key, item in pairs(value) do
        if type(key) ~= 'string' then error('unavailable') end
        pieces[#pieces + 1] = quote(key) .. ':' .. encode(item, seen, depth + 1)
    end
    seen[value] = nil
    return '{' .. table.concat(pieces, ',') .. '}'
end

local function optional(fn)
    local ok, value = pcall(fn)
    if ok then return value end
    return nil
end

local function identity()
    if GameConfiguration.IsNetworkMultiplayer() ~= true or
       GameConfiguration.IsAnyMultiplayer() ~= true or
       GameConfiguration.IsHotseat() ~= false or
       GameConfiguration.IsWorldBuilderEditor() ~= false or
       (GameConfiguration.IsPlayByCloud and GameConfiguration.IsPlayByCloud() ~= false) or
       Automation.IsActive() ~= false then return nil end
    local me = Game.GetLocalPlayer()
    if type(me) ~= 'number' or me < 0 or me > 63 or me%1 ~= 0 or
       Game.GetLocalObserver() ~= me then return nil end
    local p = Players[me]
    if not p or p:IsHuman() ~= true or p:IsAlive() ~= true then return nil end
    local v = PlayersVisibility[me]
    if not v or type(v.IsVisible) ~= 'function' or type(v.IsRevealed) ~= 'function' then return nil end
    return me
end

local function empire(player, me, out)
local treasury = player:GetTreasury()
local religion = player:GetReligion()
local techs = player:GetTechs()
local culture = player:GetCulture()
out.player = {
    gold=treasury:GetGoldBalance(),
    gold_per_turn=treasury:GetGoldYield() - treasury:GetTotalMaintenance(),
    faith=religion:GetFaithBalance(), faith_per_turn=religion:GetFaithYield(),
    science_per_turn=techs:GetScienceYield(), culture_per_turn=culture:GetCultureYield()
}
local research = techs:GetResearchingTech()
if research ~= nil and research >= 0 then
    local definition = GameInfo.Technologies[research]
    if definition ~= nil then out.player.research = definition.TechnologyType end
end
local civic = culture:GetProgressingCivic()
if civic ~= nil and civic >= 0 then
    local definition = GameInfo.Civics[civic]
    if definition ~= nil then out.player.civic = definition.CivicType end
end

out.units = array({})
local units = player:GetUnits()
local own_unit_ids = {}
for _, unit in units:Members() do
    -- Ownership is established before any details are inspected.
    if unit:GetOwner() == me then
        local x, y = unit:GetX(), unit:GetY()
        if x >= 0 and y >= 0 then
            local definition = GameInfo.Units[unit:GetUnitType()]
            out.units[#out.units + 1] = {
                owner_id=me, id=unit:GetID(), x=x, y=y,
                type=definition and definition.UnitType or 'UNKNOWN',
                name=Locale.Lookup(unit:GetName()),
                moves=unit:GetMovesRemaining(), max_moves=unit:GetMaxMoves(),
                damage=unit:GetDamage(), max_damage=unit:GetMaxDamage(),
                build_charges=unit:GetBuildCharges()
            }
            own_unit_ids[out.units[#out.units].id] = true
        end
    end
    if #out.units > 4096 then error('unavailable') end
end

-- Optional readiness is the same own-player API used by ActionPanel. Preserve
-- "none ready" separately from an unavailable API without encoding Lua nil.
if type(units.GetFirstReadyUnit) == 'function' then
    local ready_ok, ready = pcall(units.GetFirstReadyUnit, units)
    if ready_ok and ready == nil then
        out.first_ready_unit_checked = true
    elseif ready_ok and (type(ready) == 'table' or type(ready) == 'userdata')
        and type(ready.GetOwner) == 'function' and ready:GetOwner() == me then
        -- Ownership is checked before even looking up the ID getter.
        if type(ready.GetID) == 'function' then
            local id = ready:GetID()
            if own_unit_ids[id] then
                out.first_ready_unit_checked = true
                out.first_ready_unit_id = id
            end
        end
    end
end

-- Definitions are public rules; this does not inspect another player's queue.
local production_types = {}
for definition in GameInfo.Units() do production_types[definition.Hash] = definition.UnitType end
for definition in GameInfo.Buildings() do production_types[definition.Hash] = definition.BuildingType end
for definition in GameInfo.Districts() do production_types[definition.Hash] = definition.DistrictType end
for definition in GameInfo.Projects() do production_types[definition.Hash] = definition.ProjectType end
out.cities = array({})
for _, city in player:GetCities():Members() do
    if city:GetOwner() == me then
        local item = {
            owner_id=me, id=city:GetID(), x=city:GetX(), y=city:GetY(),
            name=Locale.Lookup(city:GetName()), population=city:GetPopulation(),
            food=city:GetYield(YieldTypes.FOOD),
            production_per_turn=city:GetYield(YieldTypes.PRODUCTION),
            gold_per_turn=city:GetYield(YieldTypes.GOLD),
            science_per_turn=city:GetYield(YieldTypes.SCIENCE),
            culture_per_turn=city:GetYield(YieldTypes.CULTURE),
            faith_per_turn=city:GetYield(YieldTypes.FAITH)
        }
        local queue = city:GetBuildQueue()
        if queue:GetSize() > 0 then
            item.production = production_types[queue:GetCurrentProductionTypeHash()]
            -- ProductionPanel (817/882/961/1048) renders -1 as "999+" and
            -- CITY_WILL_NOT_COMPLETE. It is a normal UI state, not an invalid
            -- city snapshot. A missing/unknown estimate remains optional.
            if type(queue.GetTurnsLeft) == 'function' then
                local turns_ok, turns = pcall(queue.GetTurnsLeft, queue)
                if turns_ok and turns == -1 then
                    item.production_indefinite = true
                elseif turns_ok and type(turns) == 'number' and turns >= 0 and
                       turns <= 2147483647 and turns % 1 == 0 then
                    item.production_turns = math.floor(turns)
                end
            end
        end
        out.cities[#out.cities + 1] = item
    end
    if #out.cities > 1024 then error('unavailable') end
end
end

local function choices(rows, kind, key, obj, check)
    local options = array()
    for row in rows() do
        if type(row.Index) == 'number' and obj[check](obj, row.Index) == true then
            options[#options+1] = {id=row[key], kind=kind,
                name=optional(function() return Locale.Lookup(row.Name) end)}
        end
    end
    return options
end

local function contacts(player, me)
    local diplo = player:GetDiplomacy()
    local records = array()
    for _, other in ipairs(PlayerManager.GetWasEverAliveMajors()) do
        local id = other:GetID()
        if id ~= me and diplo:HasMet(id) == true then
            local config = PlayerConfigurations[id]
            records[#records+1] = {id=id, met=true,
                civilization=config:GetCivilizationTypeName(), leader=config:GetLeaderTypeName(),
                at_war=diplo:IsAtWarWith(id)}
        end
    end
    return records
end

local function stock(player)
    local accounts = player:GetResources()
    local result = array()
    for row in GameInfo.Resources() do
        if row.ResourceClassType == "RESOURCECLASS_STRATEGIC" and
           accounts:IsResourceVisible(row.Hash) == true then
            result[#result+1] = {id=row.ResourceType, unlocked=true,
                amount=accounts:GetResourceAmount(row.ResourceType)}
        end
    end
    return result
end

local function resourceAt(vis, player, index)
    local rid = vis:GetLayerValue(VisibilityLayerTypes.RESOURCES,index)
    if type(rid) == 'number' and rid >= 0 then
        local row = GameInfo.Resources[rid]
        if row and player:GetResources():IsResourceVisible(row.Hash) == true then
            return row.ResourceType
        end
    end
end

local function cityAt(plot, x, y)
    if plot:IsCity() ~= true then return nil end
    local city = CityManager.GetCityAt(x,y)
    if not city or city:GetX() ~= x or city:GetY() ~= y then return nil end
    -- Never consult the production or inventory of another city.
    return {id=city:GetID(), owner_id=city:GetOwner(), visible=true,
        x=x, y=y, name=Locale.Lookup(city:GetName()), population=city:GetPopulation()}
end

local function scan(me, player, vis, out)
local function unit_public_integer(value, maximum)
    return type(value) == 'number' and value == value and
        value % 1 == 0 and value >= 0 and value <= maximum
end
local function unit_public_number(value)
    return type(value) == 'number' and value == value and
        value >= 0 and value <= 1000000
end
local function unit_public_read(unit, method)
    -- Called only AFTER the engine has proved per-unit detection.
    local ok, value = pcall(function()
        if type(unit[method]) ~= 'function' then return nil end
        return unit[method](unit)
    end)
    if ok then return value end
    return nil
end
local function unit_public_record(unit, x, y)
    if unit_public_read(unit, 'IsDelayedDeath') ~= false then return nil end
    local owner = unit_public_read(unit, 'GetOwner')
    local id = unit_public_read(unit, 'GetID')
    if not unit_public_integer(owner, 63) or owner == me or
       not unit_public_integer(id, 2147483647) then return nil end
    if unit_public_read(unit, 'GetX') ~= x or unit_public_read(unit, 'GetY') ~= y then
        return nil
    end
    local item = {owner_id=owner, id=id, x=x, y=y, detected=true}
    local unit_type = unit_public_read(unit, 'GetUnitType')
    if unit_public_integer(unit_type, 2147483647) and GameInfo and GameInfo.Units then
        local ok, definition = pcall(function() return GameInfo.Units[unit_type] end)
        if ok and definition and type(definition.UnitType) == 'string' and
           #definition.UnitType <= 128 and definition.UnitType:match('^[A-Z][A-Z0-9_]*$') then
            item.type = definition.UnitType
        end
    end
    local name = unit_public_read(unit, 'GetName')
    if type(name) == 'string' and #name <= 256 and Locale and type(Locale.Lookup) == 'function' then
        local ok, localized = pcall(Locale.Lookup, name)
        if ok and type(localized) == 'string' and #localized <= 256 and
           not localized:find('[%z\1-\31]') then item.name = localized end
    end
    -- Visible target stats appear in UnitPanel.ReadTargetData_Unit. Movement,
    -- build/spread charges, missions, abilities, and promotions are excluded.
    local fields = {
        {'damage', 'GetDamage'}, {'max_damage', 'GetMaxDamage'},
        {'combat', 'GetCombat'}, {'ranged_combat', 'GetRangedCombat'}
    }
    for _, field in ipairs(fields) do
        local value = unit_public_read(unit, field[2])
        if unit_public_number(value) then item[field[1]] = value end
    end
    return item
end
local function visible_units_at(plot, index)
    local empty = array({})
    -- Repeat the caller's plot guard before even obtaining the unit container.
    if vis:IsRevealed(index) ~= true or vis:IsVisible(index) ~= true then return nil end
    local gate_ok, unit_gate = pcall(function() return vis.IsUnitVisible end)
    if not gate_ok or type(unit_gate) ~= 'function' or Units == nil or
       type(Units.GetUnitsInPlotLayerID) ~= 'function' or MapLayers == nil or
       MapLayers.ANY == nil then return nil end
    local x, y = plot:GetX(), plot:GetY()
    if not unit_public_integer(x, 4095) or not unit_public_integer(y, 4095) then return nil end
    local list_ok, candidates = pcall(Units.GetUnitsInPlotLayerID, x, y, MapLayers.ANY)
    if not list_ok or type(candidates) ~= 'table' then return nil end
    local visible = {}
    local seen = {}
    for _, unit in pairs(candidates) do
        -- Absolutely no unit getters, owner/id/type reads, or counts before
        -- this engine gate, including for spies and promotion-based stealth.
        local detected_ok, detected = pcall(unit_gate, vis, unit)
        if detected_ok and detected == true then
            local item = unit_public_record(unit, x, y)
            if item ~= nil then
                local key = tostring(item.owner_id) .. ':' .. tostring(item.id)
                if not seen[key] then
                    seen[key] = true
                    visible[#visible + 1] = item
                end
            end
        end
    end
    -- Normalize only detected records so hidden units cannot affect ordering,
    -- truncation, or any reported total. There is no hidden/filtered count.
    table.sort(visible, function(a, b)
        if a.owner_id ~= b.owner_id then return a.owner_id < b.owner_id end
        return a.id < b.id
    end)
    for i = 1, math.min(#visible, 256) do empty[#empty + 1] = visible[i] end
    return empty
end
    local w,h = Map.GetGridSize()
    assert(w > 0 and h > 0 and w*h <= 100000)
    out.width, out.height = w,h
    out.wrap_x = optional(function() return w > 2 and Map.GetPlotDistance(0,0,w-1,0)==1 end)
    out.tiles = array()
    local displayYields = optional(function()
        return GameCapabilities.HasCapability("CAPABILITY_DISPLAY_PLOT_YIELDS")
    end)
    for index=0,w*h-1 do
        if vis:IsRevealed(index) == true and vis:IsVisible(index) == true then
            local plot = Map.GetPlotByIndex(index)
            assert(plot and plot:GetIndex() == index)
            local x, y = plot:GetX(), plot:GetY()
            local t = {x=x, y=y, visible=true, revealed=true, owner_id=plot:GetOwner(),
                terrain=GameInfo.Terrains[plot:GetTerrainType()].TerrainType,
                river=plot:IsRiver(), hills=plot:IsHills(), water=plot:IsWater()}
            local f, d, i = plot:GetFeatureType(), plot:GetDistrictType(), plot:GetImprovementType()
            if f >= 0 then t.feature=GameInfo.Features[f].FeatureType end
            if d >= 0 then t.district=GameInfo.Districts[d].DistrictType end
            if i >= 0 then
                t.improvement=GameInfo.Improvements[i].ImprovementType
                t.improvement_pillaged=plot:IsImprovementPillaged()
            end
            t.resource=optional(function() return resourceAt(vis, player, index) end)
            if t.resource then t.resource_visible=true end
            t.units=visible_units_at(plot,index)
            t.city=optional(function() return cityAt(plot,x,y) end)
            -- The normal plot tooltip displays these yields. No raw resource getter.
            if displayYields == true and (d == -1 or t.city) then
                t.yields=optional(function()
                    local values={}
                    for row in GameInfo.Yields() do values[row.YieldType]=plot:GetYield(row.Index) end
                    return values
                end)
            end
            out.tiles[#out.tiles+1] = t
        end
    end
end

local function capture(me)
    local p, v = Players[me], PlayersVisibility[me]
    local turn = Game.GetCurrentGameTurn()
    local out = {schema=1, mode="network", ok=true, player_id=me, turn=turn,
        active_turn=p:IsTurnActive()==true}
    empire(p,me,out)
    out.civilizations=optional(function() return contacts(p,me) end)
    out.own_resources=optional(function() return stock(p) end)
    out.research=optional(function()
        return choices(GameInfo.Technologies,'research','TechnologyType',p:GetTechs(),'CanResearch')
    end)
    out.civic=optional(function()
        return choices(GameInfo.Civics,'civic','CivicType',p:GetCulture(),'CanProgress')
    end)
    scan(me,p,v,out)
    assert(identity()==me and Game.GetCurrentGameTurn()==turn)
    return encode(out,{},0)
end

-- Frame numbers, lengths and chunk ordering are checked again by Python.
-- Escape percent and high bytes so a console code page or chunk boundary cannot break UTF-8.
local seq = 0
local last, reason = nil, nil
local function clear(code)
    last=nil
    if reason ~= code then print("C6MP1|X|"..code) end
    reason=code
end
local function publish(json)
    local wire = json:gsub('[%%\128-\255]',function(c) return string.format('%%%02X',string.byte(c)) end)
    if #wire > 6000000 then clear('too_large') return end
    seq=seq+1
    print("C6MP1|B|"..seq.."|"..#wire)
    local part=0
    for i=1,#wire,680 do
        part=part+1
        print("C6MP1|D|"..seq.."|"..part.."|"..wire:sub(i,i+679))
    end
    print("C6MP1|E|"..seq.."|"..part)
    last=json
    reason=nil
end

local dirty, elapsed, sinceWrite, lastPlayer = true, 10, 0, nil
local function mark() dirty=true end
local function reset()
    clear('loading')
    lastPlayer=nil
    elapsed=10
    mark()
end
local function update(dt)
    elapsed=elapsed+dt
    sinceWrite=sinceWrite+dt
    if elapsed < 1.5 then return end
    local me=optional(identity)
    if me == nil then
        clear('not_network_player')
        elapsed=0
        lastPlayer=nil
        return
    end
    if me ~= lastPlayer then clear('loading') lastPlayer=me dirty=true end
    if not dirty and elapsed < 10 then return end
    if UI and UI.IsProcessingMessages and UI.IsProcessingMessages() then return end
    dirty=false
    elapsed=0
    local ok,json=pcall(capture,me)
    if not ok then clear('capture_failed') return end
    if last ~= json or sinceWrite >= 40 then
        publish(json)
        sinceWrite=0
    end
end

reset()
local hooks = {}
local function listen(name, handler)
    local event=Events[name]
    if event and event.Add then
        event.Add(handler)
        hooks[#hooks+1]={event,handler}
    end
end
listen('LoadGameViewStateDone',reset)
listen('LocalPlayerChanged',reset)
for _,name in ipairs({'LocalPlayerTurnBegin','LocalPlayerTurnEnd','TurnBegin',
        'UnitMoveComplete','UnitAddedToMap','UnitRemovedFromMap','CityAddedToMap',
        'CityProductionChanged','ResearchChanged','CivicChanged','UnitDamageChanged'}) do
    listen(name,mark)
end
ContextPtr:SetShutdown(function()
    clear('closed')
    for _,pair in ipairs(hooks) do if pair[1].Remove then pair[1].Remove(pair[2]) end end
end)
ContextPtr:SetUpdate(update)
