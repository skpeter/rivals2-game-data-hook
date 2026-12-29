"""Offline collector tests: python -B -m unittest discover -s tests"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "build/test-python"))
from lupa.lua54 import LuaRuntime

COLLECTOR = (ROOT / "mod/Rivals2GameData/Scripts/main.lua").read_text(encoding="utf-8")

FAKES = r"""
now, lookups, queries = 0, {}, {}
os.clock = function() return now end
function LoopInGameThreadAfterFrames(n, fn) assert(n == 1); tick = fn end
function R2Publish(s) assert(not output); output = s end
function print(s) log = s end

local function obj(t) t.IsValid = function() return true end; return t end
function text(s) return {ToString = function() return s end} end
local function label(s) return {GetText = function() return text(s) end} end
function clock(m,s,f)
    return obj{BP_MinutesText=label(m), BP_SecondsText=label(s), BP_FramesText=label(f)}
end

menu, session, paused = 5, 4, false
gi = obj{CurrentStageSkinName=text("Wall Run")}
function gi:GetSessionState() return session end
function gi:IsPaused() return paused end
function gi:IsLocalSession() return mode ~= "NonLocal" end
for _,name in ipairs(modes) do
    gi["Is"..name] = function() return mode == name end
end
game = obj{GameplaySession={MatchEndFrame={Value=-1}}, TimeSettingInMinutes={Value=8}, StockSetting={Value=3}}
function game:IsTeamsOrCrewsEnabled() return mode == "Teams" end

local entities = {}
local function player(index, tag, palette, stocks, damage)
    entities[index+1] = obj{bActive={Value=true}, PlayerTagName={Value=text(tag)},
                            SelectedPalette={Value=text(palette)}}
    return obj{PlayerIndex=index, bIsOwnerEntityActive=true, CharacterName=text("Fleet"),
               SkinDefinition=obj{GetFName=function() return text("Fleet_Default") end},
               StockCount=stocks, Damage=damage}
end
children = {player(3, "P4", "Red", 2, 42), player(1, tag, "Blue", 3, 17)}
local box = obj{}
function box:GetChildrenCount() return #children end
function box:GetChildAt(i) return children[i+1] end
hud = obj{HorizontalBox_ActivePlayerSlots=box, WBP_HUD_MatchTimer=clock("7","34","24")}
ui = obj{CurrentScreen=hud}
function ui:GetCurrentMenuState() return menu end
local lib = obj{}
function lib:GetGameStateEntity(screen) assert(screen == hud); return game end
function lib:GetPlayerEntityForSlot(screen, slot) assert(screen == hud); return entities[slot] end

active, ranks = {3,1}, {[3]=0, [1]=1}
results = obj{}
function results:GetActivePlayerSlots()
    local slots = {}
    for i,index in ipairs(active) do slots[i] = {get=function() return index end} end
    return slots
end
function results:GetPlayerRank(index)
    table.insert(queries, index)
    return ranks[index]
end
function finish() menu, session, ui.CurrentScreen = 6, 5, results end

function FindFirstOf(name)
    table.insert(lookups, name)
    return ({RivalsGameInstance=gi, RivalsUIManagerSubsystem=ui})[name]
end
function StaticFindObject(path)
    assert(path == "/Script/Rivals2.Default__RivalsGameBlueprintFunctionLibrary")
    table.insert(lookups, path)
    return lib
end
"""


class CollectorTest(unittest.TestCase):
    modes = ("OnlineSession ReplayMode TrainingMode ArcadeMode BotMatchMode "
             "TrialsMode TutorialMode TargetBreak CrewsSession").split()

    def setUp(self):
        self.lua = LuaRuntime()
        self.g = self.lua.globals()
        self.g.modes = self.lua.table_from(self.modes)
        self.g.tag = 'Zoë "雪"\\🎮' + "".join(map(chr, range(32)))
        self.lua.execute(FAKES)
        self.lua.execute(COLLECTOR, name="main.lua")

    def step(self, state, changes=""):
        self.lua.execute(changes)
        self.g.output = None
        self.g.now += 0.25
        self.g.tick()
        self.assertIsNotNone(self.g.output, self.g.log)
        data = json.loads(self.g.output)
        self.assertEqual(data["state"], state)
        self.assertIs(data["is_match"], state in ("in_game", "paused"))
        self.assertIs(data["is_results_screen"], state == "results")
        if state != "results":
            self.assertIsNone(data["winner_slot"])
        if state not in ("in_game", "paused", "game_end", "results"):
            self.assertEqual(data["players"], [])
            self.assertIsNone(data["remaining_frames"])
            if state != "versus":
                self.assertIsNone(data["stage"])
        return data

    def test_json_and_mirror_slots(self):
        self.assertEqual(self.step("in_game")["players"], [
            dict(slot=2, active=True, name=self.g.tag, character="Fleet", skin="Fleet_Default",
                 palette="Blue", stocks=3, damage=17),
            dict(slot=4, active=True, name="P4", character="Fleet", skin="Fleet_Default",
                 palette="Red", stocks=2, damage=42),
        ])

    def test_timer_and_pause(self):
        self.assertEqual(self.step("in_game")["remaining_frames"], 27264)
        for _ in range(2):
            self.assertEqual(self.step("paused", "paused=true")["remaining_frames"], 27264)
        resumed = self.step("in_game", 'paused=false; hud.WBP_HUD_MatchTimer=clock("0","01","05")')
        self.assertEqual(resumed["remaining_frames"], 65)

    def test_initial_zero_stock_frame(self):
        self.step("loading", "children[1].StockCount=0; children[2].StockCount=0")
        self.step("in_game", "children[1].StockCount=3; children[2].StockCount=3")

    def test_unavailable_timer(self):
        for change in ("game.TimeSettingInMinutes.Value=0", "hud.WBP_HUD_MatchTimer=nil",
                       'hud.WBP_HUD_MatchTimer=clock("1","60","0")',
                       'hud.WBP_HUD_MatchTimer=clock("","01","0")'):
            with self.subTest(change=change):
                self.g.game.TimeSettingInMinutes.Value = 8
                self.assertIsNone(self.step("in_game", change)["remaining_frames"])

    def test_timeout_waits_for_ranks_not_stocks(self):
        end = self.step("game_end", """
            hud.WBP_HUD_MatchTimer=clock("0","0","0")
            game.GameplaySession.MatchEndFrame.Value=100
        """)
        self.assertEqual(end["remaining_frames"], 0)
        self.assertEqual(self.step("game_end", "children[1].StockCount=0"), end)
        self.assertIsNone(self.step("results", "finish(); session=4")["winner_slot"])
        self.assertEqual(len(self.g.queries), 0)
        result = self.step("results", "session=5")
        self.assertEqual(result["players"], end["players"])
        self.assertEqual(result["winner_slot"], 4)
        self.assertCountEqual(self.g.queries.values(), [1, 3])
        self.assertEqual(self.step("results", "ranks={}"), result)

    def test_inconclusive_results(self):
        self.step("in_game", "children[1].StockCount=0")
        for flag in ("bWasMatchJustCancelled", "bWasMatchJustForfeited"):
            self.g.gi[flag] = True
            self.assertIsNone(self.step("results", "finish()")["winner_slot"])
            self.g.gi[flag] = False
        for change in ("finish(); ui.CurrentScreen=nil", "finish(); active={}",
                       "active={0,1}", "active={3,1}; ranks={[1]=0}", "ranks[3]=0"):
            with self.subTest(change=change):
                self.assertIsNone(self.step("results", change)["winner_slot"])
        self.assertEqual(self.step("results", "ranks[3]=1")["winner_slot"], 2)

    def test_quit_clears_match(self):
        self.step("paused", "paused=true")
        self.step("character_select", "menu=2")
        self.step("menu", "finish()")
        self.assertEqual(len(self.g.queries), 0)

    def test_rematch_and_cached_lookups(self):
        self.step("in_game", "children[2].StockCount=0")
        self.assertEqual(self.step("results", "finish()")["winner_slot"], 4)
        self.step("character_select", "menu=2")
        self.step("stage_select", "menu=3")
        vs = self.step("versus", 'menu=4; gi.CurrentStageSkinName=text("Forest")')
        self.assertEqual(vs["stage"], "Forest")
        new = self.step("in_game", """
            menu, session, ui.CurrentScreen = 5, 4, hud
            for _,w in ipairs(children) do w.StockCount, w.Damage = 3, 0 end
            hud.WBP_HUD_MatchTimer = clock("8","00","00")
        """)
        self.assertEqual(new["stage"], "Forest")
        self.assertEqual(new["remaining_frames"], 28800)
        self.assertEqual([(p["stocks"], p["damage"]) for p in new["players"]], [(3, 0)] * 2)
        self.assertIsNone(self.step("results", "finish(); ranks={}")["winner_slot"])
        self.assertEqual(len(self.g.lookups), 3)

    def test_unsupported_modes(self):
        self.step("in_game")
        for mode in ["NonLocal", *self.modes, "Teams"]:
            with self.subTest(mode=mode):
                self.g.mode = mode
                self.step("unsupported")
        self.step("unsupported", "mode=nil; gi.bInStoryMode=true")
        self.step("waiting", "gi.bInStoryMode=false; children[3]=children[1]")


if __name__ == "__main__":
    unittest.main()
