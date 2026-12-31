if type(R2Publish) ~= "function" then
    print("[Rivals2GameData] Native binding missing; exporter disabled.\n")
    return
end

-- Only the game instance, its subsystems and a class default object persist.
-- Never carry a HUD, player, or struct wrapper into the next frame.
local gi, ui, lib, rs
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

local replay -- filename of the replay being watched, nil in live play
local function encode(state, snapshot, winner)
    local players = {}
    for i,p in ipairs(snapshot.players or {}) do
        players[i] = string.format(
            '{"slot":%d,"active":true,"name":%s,"character":%s,"skin":%s,"palette":%s,"stocks":%s,"damage":%s}',
            p.slot, json(p.name), json(p.character), json(p.skin), json(p.palette), json(p.stocks), json(p.damage))
    end
    return string.format(
        '{"state":%s,"is_match":%s,"is_replay":%s,"is_results_screen":%s,"stage":%s,"remaining_frames":%s,"winner_slot":%s,"players":[%s]}',
        json(state), json(state=="in_game" or state=="paused"), json(replay~=nil), json(state=="results"),
        json(snapshot.stage), json(snapshot.frames), json(winner or nil), table.concat(players,","))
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
    return gi:IsLocalSession() and not gi:IsOnlineSession()
        and not gi:IsTrainingMode() and not gi:IsArcadeMode() and not gi:IsBotMatchMode()
        and not gi:IsTrialsMode() and not gi:IsTutorialMode() and not gi:IsTargetBreak()
        and not gi:IsCrewsSession() and not gi.bInStoryMode
end

-- IsReplayMode() can be false while a replay plays (seen when one replay is
-- started as another quits). Live matches are started from the main menu, so
-- they stop at the first check. The filename is no proof by itself: it is stale
-- after a replay, and a live match sets it to the full path of its recording.
local function replayName()
    local flagged = gi:IsReplayMode()
    if not flagged and (gi.bLocalSessionStartedFromMainMenu or not localVersus()) then return end
    if not valid(rs) then rs=FindFirstOf("RivalsReplaySubsystem") end
    local name = valid(rs) and text(rs:GetReplayFilename())
    if flagged then return name or "" end
    if name and not name:find("[/\\]") then return name end
end

-- Replays have no results screen. Only a KO gives an unambiguous winner.
local function lastStanding(players)
    local a,b = players[1],players[2]
    if a.stocks>0 and b.stocks==0 then return a.slot end
    if b.stocks>0 and a.stocks==0 then return b.slot end
end

-- The next replay can start without leaving the HUD, which then still shows
-- the previous match. Wait until its stocks and skins match the new players.
local function replayReady(hud, game, players)
    if game.GameplaySession.GameplayFrame.Value <= 0 then return false end
    for _,p in ipairs(players) do
        local e = lib:GetPlayerEntityForSlot(hud, p.slot)
        local skin = e:GetSkin()
        if e.StocksRemaining.Value ~= p.stocks or not valid(skin)
            or text(skin:GetFName()) ~= p.skin then return false end
    end
    return true
end

local function collect(menu)
    local name = menu == 5 and replayName() or nil
    if name ~= replay then replay, last, winner = name, nil, nil end
    if replay and valid(rs) and rs:IsLoadingReplay() then return clear("loading") end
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
    if ended and last and last.ended then return encode("game_end", last, replay and lastStanding(last.players)) end
    local players = readPlayers(screen)
    if not players then
        if ended and last then return encode("game_end", last, replay and lastStanding(last.players)) end
        return clear("waiting")
    end
    -- The HUD can briefly have both characters but no initialized stocks. In a
    -- replay this also happens midway, when the HUD is put back on screen.
    if not ended and (replay or not last) and players[1].stocks==0 and players[2].stocks==0
        and game.StockSetting.Value>0 then
        if not last then return clear("loading") end
        return encode(gi:IsPaused() and "paused" or "in_game", last)
    end
    if replay and not last and not replayReady(screen, game, players) then return clear("loading") end
    last = {players=players, stage=text(gi.CurrentStageSkinName), frames=clock(screen, game), ended=ended}
    return encode(ended and "game_end" or gi:IsPaused() and "paused" or "in_game", last,
        ended and replay and lastStanding(players))
end

local matchHz = 20
if type(R2ExportHz) == "function" then
    local hz = R2ExportHz()
    if type(hz) == "number" and hz >= 1 and hz <= 60 then matchHz = hz end
end
local matchInterval, menuInterval = 1/matchHz, 1/math.min(4, matchHz)
local due, nextError, interval = 0, 0, menuInterval
local status
local function tick()
    if not valid(gi) then gi=FindFirstOf("RivalsGameInstance") end
    if not valid(ui) then ui=FindFirstOf("RivalsUIManagerSubsystem") end
    if not valid(lib) then lib=StaticFindObject("/Script/Rivals2.Default__RivalsGameBlueprintFunctionLibrary") end
    if not valid(gi) or not valid(ui) or not valid(lib) then return end
    local menu = ui:GetCurrentMenuState()
    interval = (menu==5 or menu==4) and matchInterval or menuInterval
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
print("[Rivals2GameData] Collector ready ("..matchHz.." Hz)\n")
