"""Install only our folder and mods.txt entry. Never replace UE4SS settings."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
MODS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Rivals 2\Rivals2\Binaries\Win64\ue4ss\Mods")
NAME = "Rivals2GameData"
DEST = MODS / NAME

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode not in ("probe", "test", "install"):
        raise SystemExit("use probe, test or install")
    scripts = DEST / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    probe = (ROOT / "tools/probe.lua").read_text(encoding="utf-8")
    probe = probe.replace("@SAMPLE@", str(ROOT / "tools/sample.lua"))
    if "--versus" in sys.argv:
        scenario = (ROOT / "tools/versus.lua").read_text(encoding="utf-8")
        probe = probe.replace("-- @SCENARIO@", "local scenario=assert(load([==[" + scenario +
                              "]==],'versus','t',env))").replace("-- @RUN@", "scenario()")
    if mode == "probe":
        (scripts / "main.lua").write_text(probe, encoding="utf-8")
    else:
        src = ROOT / "mod" / NAME
        (DEST / "dlls").mkdir(exist_ok=True)
        shutil.copyfile(src / "dlls/main.dll", DEST / "dlls/main.dll")
        if not (DEST / "config.ini").exists():
            shutil.copyfile(src / "config.ini", DEST / "config.ini")
        shutil.copyfile(src / "Scripts/main.lua", scripts / "main.lua")
        if mode == "test":
            with (scripts / "main.lua").open("ab") as f:
                f.write(b"\n" + (ROOT / "tools/profile.lua").read_bytes())
                f.write(b"\n" + probe.encode("utf-8"))
    config = MODS / "mods.txt"
    data = config.read_bytes()
    if NAME.encode() not in data:
        with config.open("ab") as f:
            if not data.endswith(b"\n"):
                f.write(b"\r\n")
            f.write(b"Rivals2GameData : 1\r\n")
    print(mode, DEST)
