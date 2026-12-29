"""Package only distributable files, never the installed development copy."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--version", default="0.1.0", help="Release version used in the zip name.")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
mod = root / "mod/Rivals2GameData"
target = root / f"dist/Rivals2GameData-{args.version}.zip"
files = {f"Mods/Rivals2GameData/{name}": mod / name
         for name in ("config.ini", "Scripts/main.lua", "dlls/main.dll")}
files.update({Path(name).name: root / name for name in
              ("README.md", "COMPATIBILITY.md", "example.json", "tools/receiver.py")})
script = (mod / "Scripts/main.lua").read_text(encoding="utf-8")
if any(marker in script for marker in ("[Probe]", "[Profile]", "io.open(", "load(", "OnButtonPressed")):
    raise SystemExit("Refusing to package test instrumentation")
if not all(path.is_file() for path in files.values()):
    raise SystemExit("Missing release input; run build and live capture first")
if not json.loads((root / "example.json").read_text(encoding="utf-8"))["is_match"]:
    raise SystemExit("Expected a live example")
target.parent.mkdir(exist_ok=True)
with ZipFile(target, "w", ZIP_DEFLATED) as archive:
    for name, path in files.items():
        archive.write(path, name)
with ZipFile(target) as archive:
    assert archive.testzip() is None
    assert set(archive.namelist()) == set(files)
print(target)
