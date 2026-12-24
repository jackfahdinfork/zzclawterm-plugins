"""GitHub Releases layout and transport for official native components."""
import json
from pathlib import Path
import os
import re
import subprocess
import tempfile
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlsplit

from components import IDS, MAX_ARCHIVE, component_platforms, digest

REPOSITORY = "jackfahdinfork/zzclawterm-plugins"
BASE = f"https://github.com/{REPOSITORY}/releases/download"
MAX_INDEX = 4 * 1024 * 1024

# Keep release titles focused on the component being distributed. The host
# application name belongs in the release notes and repository context, not in
# every component title.
COMPONENT_TITLES = {
    "android": "Android Helper",
    "rdp": "RDP Helper",
    "vnc": "VNC Helper",
    "spice": "SPICE Helper",
    "x11": "X11 Server",
    "browser": "Browser Helper",
    "mtp": "MTP Helper",
}


def tag(component):
    if component not in IDS:
        raise ValueError("unknown component")
    return "x11-ipc2" if component == "x11" else f"native-{component}"


def index_url(component):
    return f"{BASE}/{tag(component)}/index.json"


def archive_name(component, version, target, runtime):
    if (target, runtime) not in component_platforms(component) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("invalid component asset identity")
    # X11 has a single Windows target. Other targets can have several glibc baselines.
    suffix = "" if component == "x11" else f"-{runtime}"
    return f"{component}-{version}-{target}{suffix}.zip"


def archive_url(component, version, target, runtime):
    return f"{BASE}/{tag(component)}/{archive_name(component, version, target, runtime)}"


def release_title(component, version):
    try:
        name = COMPONENT_TITLES[component]
    except KeyError:
        raise ValueError("unknown component") from None
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("invalid component version")
    return f"{name} · v{version}"


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if (not req.full_url.startswith(BASE + "/") or url.scheme != "https"
                or url.netloc != "release-assets.githubusercontent.com"
                or not url.path.startswith("/github-production-release-asset/") or url.fragment):
            raise ValueError("untrusted release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, destination, limit):
    if not url.startswith(BASE + "/") or not re.fullmatch(r"[\w-]+/[\w.-]+\.(zip|json)", url[len(BASE)+1:]):
        raise ValueError("untrusted release URL")
    request = Request(url, headers={"User-Agent": "zzclawterm-native-release/1"})
    with build_opener(AssetRedirect).open(request, timeout=30) as response, destination.open("wb") as output:
        size = 0
        while chunk := response.read(65536):
            size += len(chunk)
            if size > limit:
                raise ValueError("native download exceeds limit")
            output.write(chunk)


def gh(*args, missing_ok=False):
    env = os.environ.copy()
    env.pop("NATIVE_SIGNING_KEY_B64", None)
    result = subprocess.run(["gh", *args], capture_output=True, text=True, env=env)
    if result.returncode:
        if missing_ok and "(HTTP 404)" in result.stderr:
            return None
        raise RuntimeError(f"GitHub {args[0]} failed: {result.returncode}")
    return result.stdout


class Release:
    def __init__(self, component):
        self.component = component
        self.tag = tag(component)
        self.api = f"repos/{REPOSITORY}/releases"

    def assets(self):
        release = self.release()
        if release is None:
            return None
        return {a["name"]: a["id"] for a in release["assets"]}

    def release(self):
        raw = gh("api", f"{self.api}/tags/{self.tag}", missing_ok=True)
        if raw is None:
            return None
        release = json.loads(raw)
        if release["draft"] or release["tag_name"] != self.tag:
            raise ValueError("unexpected GitHub Release")
        return release

    def update_title(self, title):
        release = self.release()
        if release is None or release["name"] == title:
            return
        gh("api", "--method", "PATCH", f"{self.api}/{release['id']}", "-f", f"name={title}")

    def fetch_index(self, path):
        assets = self.assets()
        if assets is None:
            return None
        if "index.json" not in assets:
            raise RuntimeError("existing release is missing its signed index")
        # Read the exact asset revision for publication; a cached public redirect
        # may still point to a previous generation just after a rename.
        raw = gh("api", f"{self.api}/assets/{assets['index.json']}", "-H", "Accept: application/octet-stream")
        path.write_text(raw, encoding="utf-8")
        return assets["index.json"]

    def upload(self, *paths):
        gh("release", "upload", self.tag, *map(str, paths), "--repo", REPOSITORY)

    def rename(self, asset, name):
        gh("api", "--method", "PATCH", f"{self.api}/assets/{asset}", "-f", f"name={name}")

    def publish(self, packages, index, previous, revision, label):
        version = label.split(" | ", 1)[0]
        title = release_title(self.component, version)
        assets = self.assets()
        if previous is None:
            if assets is not None:
                raise RuntimeError("channel created concurrently")
            gh("release", "create", self.tag, "--repo", REPOSITORY, "--target", revision,
               "--latest=false", "--title", title,
               "--notes", "ZzClawTerm 原生组件。请通过应用安装，或下载对应平台的 ZIP 离线导入。",
               *map(str, packages), f"{index}#{label}")
            return
        if not assets or assets.get("index.json") != previous:
            raise RuntimeError("release index changed before upload")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for package in packages:
                if package.name not in assets:
                    self.upload(package)
                # A retry may reuse an already uploaded ZIP, but never replace it.
                copy = root / package.name
                download(f"{BASE}/{self.tag}/{package.name}", copy, MAX_ARCHIVE)
                if digest(copy.read_bytes()) != digest(package.read_bytes()):
                    raise RuntimeError("release asset readback mismatch")
            # Stage first: --clobber would delete the live index before the upload.
            staged = root / f"pending-{digest(index.read_bytes())}.json"
            staged.write_bytes(index.read_bytes())
            if staged.name not in assets:
                self.upload(f"{staged}#{label}")
            check = root / "readback.json"
            download(f"{BASE}/{self.tag}/{staged.name}", check, MAX_INDEX)
            if check.read_bytes() != index.read_bytes():
                raise RuntimeError("staged index readback mismatch")
            assets = self.assets()
            if not assets or assets.get("index.json") != previous:
                raise RuntimeError("release index changed during upload")
            pending = assets[staged.name]
            self.rename(previous, f"previous-{previous}.json")
            try:
                self.rename(pending, "index.json")
            except Exception:
                self.rename(previous, "index.json")
                raise
            self.update_title(title)
