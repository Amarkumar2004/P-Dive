"""Build dist/P-Dive-Setup.exe from this folder. Downloads nothing: it packs the Python and the libraries that are already here
and uses the .NET Framework compiler in Windows. Never packed: storage (key, wishes, logs), tests, references, local profiles.

usage: .venv/Scripts/python.exe tools/build_setup.py
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DIST = ROOT/"dist"
CSC = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
OURS = ("core", "desktop", "engines", "providers", "config")
HELPERS = (".runtime/pdive-control/PDiveControl.exe", ".runtime/pdive-shell/ShellReader.exe")
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "lib2to3", "turtledemo", "distutils", "pydoc_data", "msilib", "venv"}
# Parts of libraries that P-Dive never loads. Without them the setup stays below the 100 MiB GitHub allows for a file.
UNUSED = {"onnxruntime": {"transformers", "tools", "quantization"}}
SKIP_PACKAGES = re.compile(r"(pip|setuptools|uv|pytest|_pytest|pluggy|iniconfig|pygments|pkg_resources|_distutils_hack)([-.].*)?|.*\.pth|py\.py", re.I)
SKIP_FILES = re.compile(r"\.(pyc|pdb|log|new)$|^opencv_videoio_ffmpeg|^_test.*\.pyd$|^_avif\..*\.pyd$|^reference-settings\.json$", re.I)
PRIVATE = re.compile(r"(^|/)(storage|references|\.env[^/]*|\.cache|tests|[^/]*\.dpapi)(/|$)", re.I)
# Only what is packed may be imported, whatever else is installed or set on that PC.
PATHS = "Lib\nDLLs\nLib\\site-packages\n..\n"


def files(folder, to, skip=frozenset()):
    for here, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if f not in {"__pycache__", "tests"} and not (Path(here) == folder and f in skip)]
        for name in names:
            path = Path(here)/name
            if not SKIP_FILES.search(name):
                yield path, f"{to}/{path.relative_to(folder).as_posix()}"


def content():
    base = Path(sys.base_prefix)
    for path in base.iterdir():
        if path.suffix == ".dll" or path.name in {"python.exe", "pythonw.exe", "LICENSE.txt"}:
            yield path, f"python/{path.name}"
    yield from files(base/"DLLs", "python/DLLs")
    yield from files(base/"Lib", "python/Lib", SKIP_LIB)
    yield from files(base/"tcl", "python/tcl")
    to = "python/Lib/site-packages"
    for path in (ROOT/".venv/Lib/site-packages").iterdir():
        if path.name == "__pycache__" or SKIP_PACKAGES.fullmatch(path.name):
            continue
        yield from files(path, f"{to}/{path.name}", UNUSED.get(path.name, frozenset())) if path.is_dir() else [(path, f"{to}/{path.name}")]
    for name in OURS:
        yield from files(ROOT/name, name)
    for name in HELPERS:
        yield ROOT/name, name


def compile_to(exe, *more):
    names = ("System.Windows.Forms", "System.Drawing", "Microsoft.CSharp", "System.Core", "System.IO.Compression")
    done = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", f"/out:{exe}", f"/win32icon:{ROOT/'desktop/p-dive.ico'}",
                           *(f"/r:{name}.dll" for name in names), *map(str, more)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode:
        raise SystemExit("Not compiled: " + done.stdout.decode("mbcs", "replace")[:2000])


def main():
    from engines import native
    native.ensure()
    DIST.mkdir(exist_ok=True)
    launcher, remover, pack = DIST/"P-Dive.exe", DIST/"Uninstall.exe", DIST/"payload.zip"
    compile_to(launcher, ROOT/"tools/PDive.cs")
    compile_to(remover, ROOT/"tools/Setup.cs")
    chosen = [*content(), (launcher, "P-Dive.exe"), (remover, "Uninstall.exe")]
    bad = [name for _, name in chosen if PRIVATE.search(name) and not name.startswith("python/Lib/site-packages/")]
    if bad:
        raise SystemExit(f"Private files would be packed: {bad[:5]}")
    later = time.localtime(time.time() + 60)[:6]        # helpers must be newer than their sources, or they are built again
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        out.writestr("python/python311._pth", PATHS)
        for path, name in chosen:
            if name in HELPERS:
                out.writestr(zipfile.ZipInfo(name, later), path.read_bytes(), zipfile.ZIP_DEFLATED)
            else:
                out.write(path, name)
    setup = DIST/"P-Dive-Setup.exe"
    compile_to(setup, f"/resource:{pack},payload", ROOT/"tools/Setup.cs")
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    (DIST/"P-Dive-Setup.exe.sha256").write_text(f"{digest}  P-Dive-Setup.exe\n", encoding="ascii")
    size = sum(path.stat().st_size for path, _ in chosen)
    for part in (launcher, remover, pack):
        part.unlink()
    print(f"Built {setup}: {setup.stat().st_size/1e6:.0f} MB, {len(chosen)} files, {size/1e6:.0f} MB installed")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 11) or not CSC.exists():
        raise SystemExit("Run it with this project's .venv on Windows.")
    main()
