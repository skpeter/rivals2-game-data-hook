"""Build the x64 UE4SS 4.0.0 mod locally, without installing or loading it."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
SDK = BUILD / "ue4ss"
FMT = BUILD / "fmt"
REPO = "UE4SS-RE/RE-UE4SS"
RELEASE_SHA256 = "251ad0d1381a241750e036f5918cbf2b5d7ec58ebc608cb2dd09d459d0c81e45"


def checkout(path, repo, tag, revision):
    if not path.exists():
        subprocess.run(["gh", "repo", "clone", repo, path, "--", "--depth", "1",
                        "--branch", tag], check=True)
    head = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True)
    if head.strip() != revision:
        raise SystemExit(f"Expected {repo} {tag} at {path}; existing checkout left intact.")


def release_dll(work):
    archive = BUILD / "UE4SS_v4.0.0.zip"
    if not archive.exists():
        subprocess.run(["gh", "release", "download", "v4.0.0", "--repo", REPO,
                        "--pattern", archive.name, "--dir", BUILD], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != RELEASE_SHA256:
        raise SystemExit(f"UE4SS v4.0.0 release checksum mismatch: {archive}")
    with zipfile.ZipFile(archive) as z:
        return Path(z.extract("ue4ss/UE4SS.dll", work))


def setup_msvc():
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output(
        [vswhere, "-latest", "-products", "*", "-version", "[17,18)", "-requires",
         "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath", "-utf8"],
        encoding="utf-8").strip()
    if not vs:
        raise SystemExit("VS 2022 with x64 C++ build tools is required.")
    vcvars = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    output = subprocess.check_output(
        f'cmd.exe /d /u /c call "{vcvars}" >nul && set', encoding="utf-16le")
    # Windows resolves executables using the parent process's PATH.
    os.environ.update(line.split("=", 1) for line in output.splitlines()
                      if "=" in line and not line.startswith("="))


def import_library(work, dll):
    # The release ships no .lib. Use the actual decorated exports, not guessed ABI names.
    exports = subprocess.check_output(["dumpbin", "/nologo", "/exports", dll],
                                      cwd=work, text=True, errors="replace")
    names = re.findall(r"^\s*\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)", exports, re.M)
    symbols = [s for s in names if "CppUserModBase@RC@@" in s or "LuaMadeSimple@RC@@" in s]
    if not symbols:
        raise SystemExit(f"No UE4SS C++ mod or LuaMadeSimple exports found in {dll}")
    (work / "UE4SS.def").write_text("LIBRARY UE4SS.dll\nEXPORTS\n" + "\n".join(symbols) + "\n",
                                    encoding="ascii")
    subprocess.run(["lib", "/nologo", "/machine:x64", "/def:UE4SS.def", "/out:UE4SS.lib"],
                   cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ue4ss-dll", type=Path, help="Use a local DLL instead of the official release.")
    args = parser.parse_args()
    work = BUILD / "native"
    sources = sorted((ROOT / "native").glob("*.cpp"))
    if not sources:
        raise SystemExit("No native/*.cpp files to build.")
    output = ROOT / "mod/Rivals2GameData/dlls/main.dll"
    work.mkdir(parents=True, exist_ok=True)
    setup_msvc()
    checkout(SDK, REPO, "v4.0.0", "30afe5fff94a94c2313e220b2002059a080da9a0")
    checkout(FMT, "fmtlib/fmt", "11.2.0", "40626af88bd7df9a5fb80be7b25ac85b122d6c21")
    import_library(work, args.ue4ss_dll.resolve() if args.ue4ss_dll else release_dll(work))

    # GUITab.hpp needs no symbols from GUI.hpp. Skip its ImGui/Unreal dependency
    # tree without redefining GUITab, CppUserModBase, or any Lua types.
    shim = work / "include/GUI/GUI.hpp"
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text("#pragma once\n", encoding="ascii")
    includes = [work / "include", SDK / "UE4SS/include", FMT / "include"]
    includes.extend(SDK / "deps/first" / name / "include"
                    for name in ("File", "Input", "String", "LuaMadeSimple", "LuaRaw"))
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "cl", "/nologo", "/std:c++20", "/EHsc", "/MD", "/O2", "/LD", "/utf-8",
        "/Zc:preprocessor", "/DNDEBUG", "/DHAS_INPUT", "/DNOMINMAX", "/DWIN32_LEAN_AND_MEAN",
        "/D_DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR", *[f"/I{p}" for p in includes], *sources,
        "/link", f"/OUT:{output}", f"/IMPLIB:{output.stem}.lib", "UE4SS.lib",
        "ws2_32.lib", "iphlpapi.lib", "ole32.lib", "oleaut32.lib", "uuid.lib",
    ], cwd=work, check=True)
    print(f"Built {output}")


if __name__ == "__main__":
    main()
