if type(R2Publish) ~= "function" then
    print("[Rivals2GameData] Native binding missing; exporter disabled.\n")
    return
end

-- Only the game instance, UI subsystem and a class default object persist.
-- Never carry a HUD, player, or struct wrapper into the next frame.
local gi, ui, lib
local function valid(o) return o and o:IsValid() end
local function text(s)
    local v = s:ToString()
    if v ~= "" and v ~= "None" then return v end
    return nil
end

local function json(v)
    if v == nil then return "null" end
    if type(v) ~= "string" then return tostring(v) end
    return '"' .. v:gsub('[%z\1-\31\\"]', function(c)
        if c == '"' or c == '\\' then return '\\' .. c end
        return string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function encode(state, snapshot, winner)
    local players = {}
    for i,p in ipairs(snapshot.players or {}) do
        players[i] = string.format(
            '{"slot":%d,"active":true,"name":%s,"character":%s,"skin":%s,"palette":%s,"stocks":%s,"damage":%s}',
            p.slot, json(p.name), json(p.character), json(p.skin), json(p.palette), json(p.stocks), json(p.damage))
    end
    return string.format(
        '{"state":%s,"is_match":%s,"is_results_screen":%s,"stage":%s,"remaining_frames":%s,"winner_slot":%s,"players":[%s]}',
        json(state), json(state=="in_game" or state=="paused"), json(state=="results"),
        json(snapshot.stage), json(snapshot.frames), json(winner), table.concat(players,","))
end

local function clock(hud, game)
    local timer = hud.WBP_HUD_MatchTimer
    if not valid(timer) or game.TimeSettingInMinutes.Value <= 0 then return end
    local m = tonumber(text(timer.BP_MinutesText:GetText()))
    local s = tonumber(text(timer.BP_SecondsText:GetText()))
    local f = tonumber(text(timer.BP_FramesText:GetText()))
    if m and s and f and m >= 0 and s >= 0 and s < 60 and f >= 0 and f < 60 then
        return (m*60+s)*60+f
    end
end

local function readPlayers(hud)
    local box = hud.HorizontalBox_ActivePlayerSlots
    if not valid(box) or box:GetChildrenCount() ~= 2 then return end
    local players = {}
    for i=0,1 do
        local w = box:GetChildAt(i)
        if not valid(w) or not w.bIsOwnerEntityActive then return end
        local index = w.PlayerIndex
        if index < 0 or index > 3 then return end
        local e = lib:GetPlayerEntityForSlot(hud, index+1)
        if not valid(e) or not e.bActive.Value then return end
        local skin = w.SkinDefinition
        players[i+1] = {
            slot=index+1, name=text(e.PlayerTagName.Value), character=text(w.CharacterName),
            skin=valid(skin) and text(skin:GetFName()) or nil, palette=text(e.SelectedPalette.Value),
            stocks=w.StockCount, damage=w.Damage
        }
    end
    if players[1].slot == players[2].slot then return end
    if players[1].slot > players[2].slot then players[1],players[2] = players[2],players[1] end
    return players
end

local function result(screen, players)
    -- Result getters take zero-based *active* slots. Avoid querying inactive
    -- indices: the game can return arbitrary rank data for them.
    local slots = screen:GetActivePlayerSlots()
    if #slots ~= 2 then return end
    local ranks = {}
    for _,entry in ipairs(slots) do
        local index = entry:get()
        if index+1 ~= players[1].slot and index+1 ~= players[2].slot then return end
        ranks[index+1] = screen:GetPlayerRank(index)
    end
    local a,b = players[1].slot,players[2].slot
    if ranks[a]==0 and ranks[b]==1 then return a end
    if ranks[b]==0 and ranks[a]==1 then return b end
end

local last, winner
local function clear(state)
    last, winner = nil, nil
    return encode(state, {})
end

local function localVersus()
    return gi:IsLocalSession() and not gi:IsOnlineSession() and not gi:IsReplayMode()
        and not gi:IsTrainingMode() and not gi:IsArcadeMode() and not gi:IsBotMatchMode()
        and not gi:IsTrialsMode() and not gi:IsTutorialMode() and not gi:IsTargetBreak()
        and not gi:IsCrewsSession() and not gi.bInStoryMode
end

local function collect(menu)
    if menu <= 1 then return clear("menu") end
    if not localVersus() then return clear("unsupported") end
    if menu == 2 then return clear("character_select") end
    if menu == 3 then return clear("stage_select") end
    if menu == 4 then
        last, winner = nil, nil
        return encode("versus", {stage=text(gi.CurrentStageSkinName)})
    end
    local screen = ui.CurrentScreen
    if menu == 6 and last then
        if valid(screen) and gi:GetSessionState()==5 and not winner
            and not gi.bWasMatchJustCancelled and not gi.bWasMatchJustForfeited then
            winner = result(screen, last.players)
        end
        return encode("results", last, winner)
    end
    if menu ~= 5 then return clear("menu") end
    winner = nil
    if not valid(screen) or gi:GetSessionState() ~= 4 then return clear("loading") end
    local game = lib:GetGameStateEntity(screen)
    if not valid(game) then return clear("loading") end
    if game:IsTeamsOrCrewsEnabled() then return clear("unsupported") end
    local ended = game.GameplaySession.MatchEndFrame.Value >= 0
    if ended and last and last.ended then return encode("game_end", last) end
    local players = readPlayers(screen)
    if not players then
        if ended and last then return encode("game_end", last) end
        return clear("waiting")
    end
    -- The HUD can briefly have both characters but no initialized stocks.
    if not ended and not last and players[1].stocks==0 and players[2].stocks==0
        and game.StockSetting.Value>0 then return clear("loading") end
    last = {players=players, stage=text(gi.CurrentStageSkinName), frames=clock(screen, game), ended=ended}
    return encode(ended and "game_end" or gi:IsPaused() and "paused" or "in_game", last)
end

local due, nextError, interval = 0, 0, 0.25
local status
local function tick()
    if not valid(gi) then gi=FindFirstOf("RivalsGameInstance") end
    if not valid(ui) then ui=FindFirstOf("RivalsUIManagerSubsystem") end
    if not valid(lib) then lib=StaticFindObject("/Script/Rivals2.Default__RivalsGameBlueprintFunctionLibrary") end
    if not valid(gi) or not valid(ui) or not valid(lib) then return end
    local menu = ui:GetCurrentMenuState()
    interval = (menu==5 or menu==4) and 0.05 or 0.25
    local nextStatus = R2Publish(collect(menu))
    if nextStatus ~= status then
        status = nextStatus
        print("[Rivals2GameData] "..tostring(status).."\n")
    end
end

LoopInGameThreadAfterFrames(1, function()
    local now = os.clock()
    if now < due then return end
    local success, err = pcall(tick)
    due = math.max(due+interval, now+interval*0.5)
    if not success and now >= nextError then
        print("[Rivals2GameData] Read failed: "..tostring(err).."\n")
        nextError = now+5
    end
end)
print("[Rivals2GameData] Collector ready\n")
