"""Stage a pinned Windows x64 ZzXsrv Slim release for the signed X11 component."""
import hashlib
import io
import json
import os
from pathlib import Path
import urllib.request
import zipfile

REPOSITORY = "https://github.com/jackfahdin/ZzXsrv"
VERSION = "21.1.16.2"
# The Slim assets were rebuilt from this commit without moving the original tag.
REVISION = "fb640c4807a7c534fb513f5a911158b886b4086f"
SHA256 = "d77f5f0f96bcdc00d30716a0dbe501d7179738a87728a6efab72dc987aedebfe"
STEM = f"zzxsrv-{VERSION}-x64-slim-portable"
URL = f"{REPOSITORY}/releases/download/v{VERSION}/{STEM}.zip"
TARGET = "x86_64-pc-windows-msvc"
MAX_DOWNLOAD = 64 * 1024 * 1024
REQUIRED = {"vcxsrv.exe", "xkbcomp.exe", "swrast_dri.dll", "swrastwgl_dri.dll", "dxtn.dll",
            "xkbdata/rules/base", "fonts/misc/fonts.dir", "COPYING"}


def source():
    return dict(repository=REPOSITORY, revision=REVISION, source=f"{REPOSITORY}/archive/{REVISION}.tar.gz",
                build_script="scripts/build/buildall.ps1", archive=URL, sha256=SHA256)


def validate_runtime(files):
    if json.loads(files["vcxsrv/SOURCE.json"]) != source():
        raise ValueError("Unexpected ZzXsrv release")
    if not all(files.get("vcxsrv/" + name) for name in REQUIRED | {"NOTICE.md"}):
        raise ValueError("Incomplete X11 runtime")


def stage(target: str, destination: Path) -> None:
    if target != TARGET:
        raise ValueError("X11 requires Windows x64 MSVC")
    local = os.environ.get("ZZCLAWTERM_X11_ARCHIVE")
    with (Path(local).open("rb") if local else urllib.request.urlopen(URL, timeout=90)) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("ZzXsrv Slim archive checksum mismatch")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        # Reserve inventory slots for the helper, LICENSE, NOTICE and SOURCE.
        if len(entries) > 4096 - 4 or sum(e.file_size for e in entries) > 256 * 1024 * 1024:
            raise ValueError("ZzXsrv Slim archive exceeds the runtime limits")
        seen = {"notice.md", "source.json"}
        for entry in entries:
            root, _, name = entry.filename.partition("/")
            if (root != STEM or "\\" in name or ":" in name or name.casefold() in seen
                    or any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in name.split("/"))
                    or ((entry.external_attr >> 16) & 0o170000) not in (0, 0o100000)):
                raise ValueError("Unexpected ZzXsrv Slim archive entry")
            seen.add(name.casefold())
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(archive.read(entry))
    if not all((destination / name).is_file() and (destination / name).stat().st_size for name in REQUIRED):
        raise ValueError("Incomplete X11 runtime")
    (destination / "NOTICE.md").write_text(
        "ZzXsrv is distributed under GPLv3. See COPYING, licenses/ and SOURCE.json for corresponding source.\n",
        encoding="utf-8")
    (destination / "SOURCE.json").write_text(json.dumps(source(), indent=2) + "\n", encoding="utf-8")
