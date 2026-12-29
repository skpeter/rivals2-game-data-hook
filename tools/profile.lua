-- Appended in development builds only. Compare equal windows of gameplay
-- within the same match rather than comparing two different game launches.
do
    local start,prev,window,stat=nil,nil,0,{}
    local collectTick, bypass = tick, false
    tick = function()
        if bypass then return end
        local t = os.clock()
        collectTick()
        local cost = (os.clock()-t)*1000
        stat.samples = stat.samples+1
        stat.cost = stat.cost+cost
        stat.maxCost = math.max(stat.maxCost,cost)
    end
    local function reset()
        stat={frames=0,late=0,worst=0,samples=0,cost=0,maxCost=0}
    end
    reset()
    LoopInGameThreadAfterFrames(1,function()
        if window>=8 then return end
        if not valid(ui) or ui:GetCurrentMenuState()~=5 or not valid(gi)
            or gi:IsPaused() or gi:GetSessionState()~=4 then
            start,prev=nil,nil
            bypass=false
            reset()
            return
        end
        local t=os.clock()
        start=start or t
        if t-start<3 then return end
        if not prev then
            bypass=window%2==0
            reset()
            prev=t
            return
        end
        local dt=(t-prev)*1000
        prev=t
        stat.frames=stat.frames+1
        if dt>12.5 then stat.late=stat.late+1 end
        stat.worst=math.max(dt,stat.worst)
        if t-start>=13 then
            print(("[Profile] %s %d frames %d late %.2f ms max\n"):format(
                bypass and "off" or "on",stat.frames,stat.late,stat.worst))
            if stat.samples>0 then
                print(("[Profile] %d samples %.3f ms mean %.2f ms max\n"):format(
                    stat.samples,stat.cost/stat.samples,stat.maxCost))
            end
            window=window+1
            start,prev=t-3,nil
            bypass=false
            reset()
        end
    end)
end
