-- Explicit opt-in for a single local CPU match in a development build.
-- Never advance a game that did not start from this script's main menu.
if not ok(screen) or gi:IsReplayMode() then return end
if changed then entered=os.clock() end
if not entered or os.clock()-entered<2.5 then return end
if not step and state==1 and name(screen):match("WBP_MainMenu_C") then
    step="local"
    screen:OnLocalPressed()
    entered=os.clock()
elseif step=="local" and state==1 then
    step="cpu"
    screen.BP_MainMenuLocalTabV1:OnLocalButtonReleased(0)
elseif step=="cpu" and state==2 and gi:IsLocalSession() and gi:GetSessionState()==1 then
    step="stage"
    local bs=screen.BP_CssBottomSection
    for i=0,1 do
        local b=bs["BP_PlayerSlot"..i].BP_AddCPUButton
        if b:IsVisible() then b:OnButtonPressed(0); b:OnButtonReleased(0) end
    end
    log("Check CPUs and press Start")
elseif step=="stage" and state==3 and gi:IsLocalSession() and gi:GetSessionState()==2 then
    step="done"
    for _,b in ipairs(FindAllOf("WBP_StageButton_C") or {}) do
        if b:IsVisible() then b:OnReleasedByPlayer(0); log("picked stage"); break end
    end
end
