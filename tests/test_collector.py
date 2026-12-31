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
gi = obj{CurrentStageSkinName=text("Wall Run"), bLocalSessionStartedFromMainMenu=true}
function gi:GetSessionState() return session end
function gi:IsPaused() return paused end
function gi:IsLocalSession() return mode ~= "NonLocal" end
for _,name in ipairs(modes) do
    gi["Is"..name] = function() return mode == name end
end
game = obj{GameplaySession={MatchEndFrame={Value=-1}, GameplayFrame={Value=300}}, TimeSettingInMinutes={Value=8}, StockSetting={Value=3}}
function game:IsTeamsOrCrewsEnabled() return mode == "Teams" end

entities = {}
local function player(index, tag, palette, stocks, damage)
    local skin = obj{GetFName=function() return text("Fleet_Default") end}
    entities[index+1] = obj{GetSkin=function() return skin end, bActive={Value=true}, PlayerTagName={Value=text(tag)},
                            SelectedPalette={Value=text(palette)}, StocksRemaining={Value=stocks}}
    return obj{PlayerIndex=index, bIsOwnerEntityActive=true, CharacterName=text("Fleet"),
               SkinDefinition=skin,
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

filename, loading, replayCalls = "", false, 0
local rs = obj{}
function rs:GetReplayFilename() replayCalls = replayCalls+1; return text(filename) end
function rs:IsLoadingReplay() replayCalls = replayCalls+1; return loading end

function FindFirstOf(name)
    table.insert(lookups, name)
    return ({RivalsGameInstance=gi, RivalsUIManagerSubsystem=ui, RivalsReplaySubsystem=rs})[name]
end
function StaticFindObject(path)
    assert(path == "/Script/Rivals2.Default__RivalsGameBlueprintFunctionLibrary")
    table.insert(lookups, path)
    return lib
end
"""


class CollectorTest(unittest.TestCase):
    modes = ("OnlineSession TrainingMode ArcadeMode BotMatchMode "
             "TrialsMode TutorialMode TargetBreak CrewsSession").split()

    def setUp(self):
        self.lua = LuaRuntime()
        self.g = self.lua.globals()
        self.g.modes = self.lua.table_from([*self.modes, "ReplayMode"])
        self.g.tag = 'Zoë "雪"\\🎮' + "".join(map(chr, range(32)))
        self.lua.execute(FAKES)
        self.lua.execute(COLLECTOR, name="main.lua")

    def step(self, state, changes="", replay=False):
        self.lua.execute(changes)
        self.g.output = None
        self.g.now += 0.25
        self.g.tick()
        self.assertIsNotNone(self.g.output, self.g.log)
        data = json.loads(self.g.output)
        self.assertEqual(data["state"], state)
        self.assertIs(data["is_match"], state in ("in_game", "paused"))
        self.assertIs(data["is_replay"], replay)
        self.assertIs(data["is_results_screen"], state == "results")
        if state != "results" and not (replay and state == "game_end"):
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

    REPLAY = 'mode="ReplayMode"; gi.bLocalSessionStartedFromMainMenu=false; filename="2026-A-Game1"'

    def set_stocks(self, first, second):
        """children[1] is slot 4, children[2] is slot 2; widgets and entities agree."""
        self.lua.execute(f"children[1].StockCount, children[2].StockCount = {first}, {second}\n"
                         f"entities[4].StocksRemaining.Value, entities[2].StocksRemaining.Value = {first}, {second}")

    def test_replay_plays_pauses_and_seeks(self):
        live = self.step("in_game")
        data = self.step("in_game", self.REPLAY, replay=True)
        self.assertEqual({**data, "is_replay": False}, live)
        self.step("paused", "paused=true", replay=True)
        self.set_stocks(1, 1)
        seek = self.step("in_game", 'paused=false; hud.WBP_HUD_MatchTimer=clock("2","41","15")', replay=True)
        self.assertEqual([p["stocks"] for p in seek["players"]], [1, 1])
        self.set_stocks(3, 3)
        back = self.step("in_game", 'hud.WBP_HUD_MatchTimer=clock("7","00","00")', replay=True)
        self.assertEqual([p["stocks"] for p in back["players"]], [3, 3])
        self.step("menu", 'menu=1; mode=nil')

    def test_replay_end_winner_and_seek_back(self):
        self.step("in_game", self.REPLAY, replay=True)
        self.set_stocks(1, 0)
        end = self.step("game_end", "game.GameplaySession.MatchEndFrame.Value=100", replay=True)
        self.assertEqual(end["winner_slot"], 4)
        self.assertEqual(self.step("game_end", replay=True), end)
        self.set_stocks(3, 3)
        self.assertIsNone(self.step("in_game", "game.GameplaySession.MatchEndFrame.Value=-1",
                                    replay=True)["winner_slot"])

    def test_replay_timeout_or_double_ko_has_no_winner(self):
        for stocks in ((2, 1), (0, 0)):
            with self.subTest(stocks=stocks):
                self.load_collector(self.REPLAY)
                self.set_stocks(*stocks)
                end = self.step("game_end", "game.GameplaySession.MatchEndFrame.Value=100", replay=True)
                self.assertIsNone(end["winner_slot"])

    def test_next_replay_never_shows_previous_match(self):
        self.step("in_game", self.REPLAY, replay=True)
        self.set_stocks(1, 0)
        self.step("game_end", "game.GameplaySession.MatchEndFrame.Value=100", replay=True)
        # The filename changes first, while the old match is still on the HUD.
        self.step("loading", 'filename="2026-B-Game2"; loading=true', replay=True)
        self.step("loading", "loading=false; game.GameplaySession.MatchEndFrame.Value=-1;"
                             "game.GameplaySession.GameplayFrame.Value=0", replay=True)
        self.step("loading", "game.GameplaySession.GameplayFrame.Value=4;"
                             "entities[4].StocksRemaining.Value, entities[2].StocksRemaining.Value = 3, 3",
                  replay=True)
        self.set_stocks(3, 3)
        self.step("in_game", replay=True)

    def test_replay_waits_for_the_new_characters(self):
        self.step("loading", self.REPLAY + """
            children[1].SkinDefinition={IsValid=function() return true end,
                                        GetFName=function() return text("Old_Skin") end}""", replay=True)
        self.step("in_game", "children[1].SkinDefinition=children[2].SkinDefinition", replay=True)

    def test_replay_hud_redraw_keeps_last_stocks(self):
        before = self.step("in_game", self.REPLAY, replay=True)
        self.assertEqual(self.step("in_game", "children[1].StockCount=0; children[2].StockCount=0",
                                   replay=True), before)

    def test_replay_with_replay_mode_off(self):
        """Observed in game: this must not be exported as a live match."""
        self.step("in_game", self.REPLAY + "; mode=nil", replay=True)

    def test_live_match_is_never_a_replay(self):
        # Stale name after a replay, then the path of the match being recorded.
        self.step("in_game", 'filename="2026-A-Game1"')
        self.step("in_game", 'filename="C:/Users/x/Replays/2026-C-Game1"')
        self.step("in_game", "gi.bLocalSessionStartedFromMainMenu=false")
        self.step("unsupported", 'mode="OnlineSession"; filename="2026-A-Game1"')

    def test_live_match_does_no_replay_work(self):
        self.count_publishes(5)
        for state in (1, 2, 3, 4):
            self.g.menu = state
            self.count_publishes(1)
        self.assertEqual(self.g.replayCalls, 0)
        self.assertEqual(len(self.g.lookups), 3)

    def test_replay_searches_once(self):
        self.lua.execute(self.REPLAY)
        self.count_publishes(5)
        self.assertEqual(len(self.g.lookups), 4)

    def count_publishes(self, seconds, step=0.01):
        published = 0
        end = self.g.now + seconds
        while self.g.now < end - 1e-9:
            self.g.now += step
            self.g.output = None
            self.g.tick()
            if self.g.output:
                published += 1
        return published

    def load_collector(self, setup=""):
        self.lua = LuaRuntime()
        self.g = self.lua.globals()
        self.g.modes = self.lua.table_from([*self.modes, "ReplayMode"])
        self.g.tag = 'Zoë "雪"\\🎮' + "".join(map(chr, range(32)))
        self.lua.execute(FAKES)
        if setup:
            self.lua.execute(setup)
        self.lua.execute(COLLECTOR, name="main.lua")

    def test_default_match_rate(self):
        self.assertIn("20 Hz", self.g.log)
        self.assertAlmostEqual(self.count_publishes(1), 20, delta=1)

    def test_export_hz_setting(self):
        self.load_collector("function R2ExportHz() return 10 end")
        self.assertIn("10 Hz", self.g.log)
        self.assertAlmostEqual(self.count_publishes(1), 10, delta=1)

    def test_invalid_export_hz_keeps_default(self):
        self.load_collector("function R2ExportHz() return 0 end")
        self.assertIn("20 Hz", self.g.log)
        self.assertAlmostEqual(self.count_publishes(1), 20, delta=1)

    def test_menu_rate_follows_lower_export_hz(self):
        self.load_collector("function R2ExportHz() return 2 end; menu=1")
        self.assertAlmostEqual(self.count_publishes(1), 2, delta=1)
        self.load_collector("menu=1")
        self.assertAlmostEqual(self.count_publishes(1), 4, delta=1)


if __name__ == "__main__":
    unittest.main()
