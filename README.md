# Rivals2GameData 0.1.0

Live **local versus 1v1** and **1v1 replay** data from Rivals of Aether II for a
streaming PC.
One UE4SS mod, no background application on the game PC. The Lua collector
reads the current HUD and results. A native worker serves complete JSON
snapshots over TCP and advertises on the LAN. See [example.json](example.json)
for a real CPU mirror match and [COMPATIBILITY.md](COMPATIBILITY.md) for
observations and limits.

## Install on the game PC

1. Close the game. Use Windows x64 Steam build 27514424 and the working
   **UE4SS 4.0.0 `30afe5ff`** setup. This ZIP doesn't include or configure
   UE4SS. The native DLL depends on that release's C++ ABI. Don't install
   it over another loader version. Install the Microsoft Visual C++ 2015–2022
   x64 runtime if it isn't already present.
2. From the ZIP, copy `Mods/Rivals2GameData` into
   `Rivals 2/Rivals2/Binaries/Win64/ue4ss/Mods/`. The folder should contain
   `Scripts/main.lua`, `dlls/main.dll` and `config.ini`.
3. Add `Rivals2GameData : 1` on its own line in `ue4ss/Mods/mods.txt`.
   Keep the other entries and existing settings. EngineTick and
   UObjectProcessEvent should be enabled. No other hooks are needed.
4. Start the game normally. Check `ue4ss/UE4SS.log` for `[Rivals2GameData]`
   followed by `Collector ready (20 Hz)` and `TCP and UDP ready`. Play Local → Versus
   with two players. Don't use the mod for online play.

To disable, close the game and set the entry to `Rivals2GameData : 0`.
To uninstall, remove that line and just `Mods/Rivals2GameData`. No registry,
firewall or UE4SS settings changes are required by the installer.

## Connect from a trusted LAN

Use the included `receiver.py` on the streaming PC (Python 3.10+, standard
library only). Run `python receiver.py` from the extracted ZIP directory.
It discovers a sender, prints JSON lines and reconnects automatically.
Use `python receiver.py 192.168.1.187 --once` to test a specific game PC;
substitute its current IPv4 address. In the source checkout the script is
`tools/receiver.py`. Python is not required to run the mod.

Settings live in `Rivals2GameData/config.ini`; restart the game after changes.

- `BindAddress=auto` selects one active RFC1918 IPv4 interface marked
  **Private** by Windows. Specify the game PC's local IP to pin the adapter,
  especially with VPNs or multiple LANs. `127.0.0.1` restricts access to this
  PC and suppresses discovery. Auto mode doesn't listen on loopback.
- `TcpPort=4343` is the stream. No handshake: connect, send nothing and
  read UTF-8 through each LF. Pass `--port` to the receiver if changed.
- `Discovery=1` broadcasts `roa2_game_data_hook:<computer-name>:<ipv4>`
  once per second to subnet UDP `6500`. Set `Discovery=0` for direct TCP
  only, or change `UdpPort` and the receiver's `--udp`. The announcement
  does not include the TCP port. Discovery normally won't cross routers.
- `ExportHz=20` is the match and versus snapshot rate. Allowed values are
  1 to 60. Lower values reduce how often the HUD is read. Menus stay at
  4 Hz, or at `ExportHz` if that is lower. A missing or invalid value uses 20.

This is **unencrypted and unauthenticated**. Up to eight local-subnet clients
can see player tags. Use only a trusted network. If Windows Firewall blocks
another PC, permit inbound TCP 4343 for the game executable on the Private
profile, restricted to the receiver IP or local subnet. For discovery allow
inbound UDP 6500 on the receiving PC on that profile. Direct TCP works
without UDP. Never forward these ports to the internet.

## Payload

Each line is a snapshot, not an event. Default cadence is 20 Hz during play
and 4 Hz in menus/results, or the `ExportHz` setting when that is changed.
TCP reads may split or combine lines. Use the
most recent complete line, discard stale state on disconnect, and reconnect.
If no new sample arrives for two seconds, the server drops clients and
stops broadcasting until sampling resumes. Slow readers may skip updates.

- `state`: `menu`, `character_select`, `stage_select`, `versus`, `loading`,
  `waiting`, `in_game`, `paused`, `game_end`, `results` or `unsupported`.
  `waiting` means no valid pair of HUD slots. No match data is provided
  for online play, training or teams.
- `is_replay`: true while a replay is being watched. Replays use the same
  states and fields as a live match, so **check this if you count results or
  must only show live play**. Seeking can move stocks, damage and the clock
  in either direction. `loading` separates one replay from the next.
- `stage`: stage skin name; `remaining_frames`: displayed clock at 60
  frames per second. Divide by 60 for seconds. `is_match` is true while
  playing or paused. `is_results_screen` identifies results, not the KO.
- `players`: empty outside the match, or two active entries ordered by
  **one-based slot**. Each includes `slot`, `active`, `name` (game tag),
  `character`, `skin` (asset name), `palette` (color ID), `stocks`, and
  `damage` (current HUD percent). Match by slot, not array index or tag.
- `winner_slot`: one-based slot only after the two result ranks agree on
  a winner. Final values persist through results. Replays have no results
  screen: the winner is set in `game_end` when exactly one player has stocks
  left, and stays `null` after a timeout or quit. Missing data is `null`;
  a quit isn't a win. Deduplicate repeated results in consuming software.

Inspired by [roa-game-data-hook](https://github.com/sticks-stuff/roa-game-data-hook)
and [smush_info](https://github.com/skpeter/smush_info). This is a distinct
schema, not a drop-in replacement for either. There is no WebSocket server,
replay management or advanced statistics calculation.

## Build and verify from source

Use Python 3.12, Git, GitHub CLI and Visual Studio C++ x64 Build Tools
with Windows SDK. Run from the repository root:

```powershell
python tools/build.py
python -m pip install --target build/test-python --only-binary=:all: lupa==2.9
python -B -m unittest discover -s tests -v
python -B tests/network.py
python tools/package.py --version 0.1.0
```

The build fetches pinned UE4SS and fmt headers and generates an import
library from the checksum-verified UE4SS release. `--ue4ss-dll PATH` uses
your matching local DLL instead. The zip includes only the release mod,
receiver, docs and sample. No probe or test inputs.

Pushes to `main` and version tags (`v*`) run the GitHub Actions workflow.
After tests pass, it publishes a GitHub Release with the Windows zip.
