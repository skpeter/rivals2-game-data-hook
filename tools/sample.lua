if fresh then
    traceMatch=not _G.R2Publish
    lib=StaticFindObject("/Script/Rivals2.Default__RivalsGameBlueprintFunctionLibrary")
end
if not ok(screen) then return end
if state==5 and gi:IsPaused() and _G.R2Publish and not measuring then
    measuring=true
    local send=_G.R2Publish
    local published=false
    _G.R2Publish=function(s) published=true; return send(s) end
    local t0,prev,after
    local groups={{0,0,0},{0,0,0},{0,0,0}}
    local done=false
    LoopInGameThreadAfterFrames(1,function()
        if done then return end
        if gi:IsPaused() then return end
        local t=os.clock()
        t0=t0 or t
        if prev then
            local dt=(t-prev)*1000
            local g=groups[published and 1 or after and 2 or 3]
            g[1]=g[1]+1
            g[2]=g[2]+(dt>12.5 and 1 or 0)
            g[3]=math.max(g[3],dt)
        end
        if t-t0>60 then
            done=true
            _G.R2Publish=send
            for i,v in ipairs(groups) do log("correlation",i,v[1],v[2],v[3]) end
        end
        prev,after,published=t,published,false
    end)
    log("measuring publish frames")
end
if state<4 or not gi:IsLocalSession() or gi:IsReplayMode() then return end
local g=lib:GetGameStateEntity(screen)
if not ok(g) then return end
if fresh then
    local s=g.GameplaySession
    log("gameplay",s.GameplayFrame.Value,s.MatchEndFrame.Value,s.MatchStarted.Value,s.QuitSession.Value,s.SuddenDeath.Value)
end
local key=table.concat({state,gi:GetSessionState(),g.PreviousMatchWinnerPlayerIndex.Value,g.MatchCount.Value,tostring(gi.bPlayingResultsScreenAnimation),g.GameplaySession.MatchEndFrame.Value},":")
local slots=""
for i=1,2 do
    local e=lib:GetPlayerEntityForSlot(screen,i)
    if ok(e) then
        slots=slots..string.format(" P%d stocks=%s wins=%s defeated=%s",i,e.StocksRemaining.Value,e.Wins.Value,e.GameplayFrameDefeated.Value)
    end
end
if fresh or changed or mark~=key..slots or not report or os.clock()-report>30 then
    report=os.clock()
    mark=key..slots
    log("match",mark,gi.CurrentStageSkinName:ToString(),gi:IsLocalSession(),gi.bWasMatchJustCancelled,gi.bWasMatchJustForfeited)
    if state==5 then
        local a=screen.HorizontalBox_ActivePlayerSlots
        local timer=screen.WBP_HUD_MatchTimer
        log("clock",timer.BP_MinutesText:GetText():ToString(),timer.BP_SecondsText:GetText():ToString(),timer.BP_FramesText:GetText():ToString())
        for i=0,a:GetChildrenCount()-1 do
            local w=a:GetChildAt(i)
            log("hud",w.PlayerIndex,w.StockCount,w.Damage,w.bIsOwnerEntityActive)
        end
    elseif state==6 then
        log("MVP",screen:GetMvpPlayerSlot())
        for _,slot in ipairs(screen:GetActivePlayerSlots()) do
            local i=slot:get()
            log("activeResult",i,screen:GetPlayerRank(i),screen:GetPlayerWins(i),screen:GetPlayerName(i):ToString())
        end
    end
end
