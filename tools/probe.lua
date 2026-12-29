-- Development only. Local test snippets and logging, never packaged.
do
local path = [[@SAMPLE@]]
local function log(...)
    local t = {}
    for i=1,select("#",...) do t[i] = tostring(select(i,...)) end
    print("[Probe] "..table.concat(t," ").."\n")
end
local function ok(o) return o and o.IsValid and o:IsValid() end
local function name(o) return ok(o) and o:GetFName():ToString() or "-" end
local function inspect(obj,pattern)
    local c = type(obj)=="string" and StaticFindObject("/Script/Rivals2."..obj) or obj:GetClass()
    while ok(c) and not ({Object=true,UserWidget=true,Actor=true})[name(c)] do
        local s = {}
        local function add(k)
            if not pattern or k:lower():match(pattern) then s[#s+1]=k end
        end
        c:ForEachProperty(function(p) add(name(p)) end)
        c:ForEachFunction(function(f) add(name(f).."()") end)
        log(name(c),table.concat(s," "))
        c=c:GetSuperStruct()
    end
end
local env=setmetatable({log=log,ok=ok,name=name,inspect=inspect},{__index=_G})
-- @SCENARIO@
local nextTime,prev,source,run=0
local function tick()
    local t=os.clock()
    if t<nextTime then return end
    nextTime=t+0.25
    if not ok(env.gi) then env.gi=FindFirstOf("RivalsGameInstance") end
    if not ok(env.ui) then env.ui=FindFirstOf("RivalsUIManagerSubsystem") end
    if not ok(env.ui) or not ok(env.gi) then return end
    env.screen=env.ui.CurrentScreen
    env.state=env.ui:GetCurrentMenuState()
    local key=env.state..":"..name(env.screen)..":"..tostring(env.gi:IsPauseMenuVisible())
    env.changed=key~=prev
    if env.changed then log("phase",key); prev=key end
    -- @RUN@
    if env.state==5 and not env.changed and not env.traceMatch then return end
    local file=io.open(path,"r")
    if not file then return end
    local text=file:read("a"); file:close()
    env.fresh=source~=text
    if env.fresh then
        source=text
        local err
        run,err=load(text,"sample","t",env)
        if err then log(err) end
    end
    if run then
        local success,e=pcall(run)
        if not success then log(e); run=nil end
    end
end
LoopInGameThreadAfterFrames(1,function()
    local success,e=pcall(tick)
    if not success then log(e) end
end)
log("ready")
end
