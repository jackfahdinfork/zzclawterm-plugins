"""Stage the pinned Windows x64 ZzXsrv build for the signed X11 component."""
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
REVISION = "8e6ba761846bc9ed866faf0f1c1dfd1942ed0b13"
REPOSITORY = "https://github.com/jackfahdin/ZzXsrv"
TARGET = "x86_64-pc-windows-msvc"


def prepare(target: str) -> Path:
    if target != TARGET:
        raise ValueError("X11 requires Windows x64 MSVC")
    source = ROOT.parent / "xs"
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip() != REVISION:
        raise ValueError("Unexpected ZzXsrv revision")
    dist = source / "dist/x64/Release"
    for name in ("vcxsrv.exe", "xkbcomp.exe"):
        if not (dist / name).is_file():
            raise FileNotFoundError(name)
    runtime = ROOT / "target/x11-runtime" / target
    if runtime.exists():
        shutil.rmtree(runtime)

    def exclude(directory, names):
        # The optional bitmap collections exceed the signed inventory limit.
        return [name for name in names if name.lower() in {"75dpi", "100dpi", "x0.hosts", ".xdefaults"}
                or (name.lower().endswith(".exe") and name.lower() not in {"vcxsrv.exe", "xkbcomp.exe"})]

    shutil.copytree(dist, runtime, ignore=exclude)
    shutil.copy2(source / "COPYING", runtime / "COPYING")
    (runtime / "NOTICE.md").write_text(
        "ZzXsrv is distributed under GPLv3. See COPYING, licenses/ and SOURCE.json for corresponding source.\n",
        encoding="utf-8")
    (runtime / "SOURCE.json").write_text(json.dumps(dict(
        repository=REPOSITORY, revision=REVISION, source=f"{REPOSITORY}/archive/{REVISION}.tar.gz",
        build_script="scripts/build/buildall.ps1"), indent=2) + "\n", encoding="utf-8")
    return runtime
