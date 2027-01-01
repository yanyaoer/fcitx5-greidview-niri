"""Shared stable-release discovery and compatibility rules."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO = "yanyaoer/fcitx5-greidview-niri"
API = "https://api.github.com/repos/" + REPO + "/releases"
BASE = Path("/opt/fcitx5-grid/share/versions")
NAME = r"fcitx5-(?:grid|algo-[a-z0-9][a-z0-9-]{0,47})"
VER = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}-[0-9]{1,6}"
FORMATS = {
    "fedora": re.compile(rf"({NAME})-({VER})\.fc([0-9]{{2,3}})\.x86_64\.rpm"),
    "ubuntu": re.compile(rf"({NAME})_({VER})ubuntu([0-9]{{2}}\.(?:04|10))_amd64\.deb"),
}
MINIMUM = {"fedora": (43,), "ubuntu": (24, 4)}


def distro(system):
    match = re.fullmatch(r"(fedora)([0-9]{2,3})|(ubuntu)([0-9]{2}\.(?:04|10))", system)
    if match:
        return (match[1] or match[3]), version(match[2] or match[4])
    raise RuntimeError(f"不支持的发行版 {system}，需要 Fedora 43+ 或 Ubuntu 24.04+")


def detect(quiet=False):
    info = platform.freedesktop_os_release()
    system = info.get("ID", "") + info.get("VERSION_ID", "")
    arch = platform.machine()
    if arch not in ("x86_64", "amd64"):
        raise RuntimeError(f"本机架构为 {arch}，当前仅发布 x86_64 安装包")
    family, host = distro(system)
    if host < MINIMUM[family]:
        raise RuntimeError(f"{system} 版本过低，需要 Fedora 43+ 或 Ubuntu 24.04+")
    if not quiet:
        print(f"检测到 {system} ({arch})")
    return system


INDEX = f"https://raw.githubusercontent.com/{REPO}/installer/release-index.json"


def gh_request(endpoint, *, output=None):
    """Let gh use the user's keyring. Never request the credential itself."""
    if not shutil.which("gh"):
        return None
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    env.pop("GH_DEBUG", None)
    if not env.get("GH_TOKEN") and not env.get("GITHUB_TOKEN") and env.get("gh_token"):
        env["GH_TOKEN"] = env["gh_token"]
    media = "application/octet-stream" if output else "application/vnd.github+json"
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "-H", "Accept: " + media,
             f"repos/{REPO}/releases{endpoint}"],
            env=env, stdin=subprocess.DEVNULL, stdout=output or subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=1800 if output else 25, check=True)
        return True if output else result.stdout
    except (OSError, subprocess.SubprocessError):
        return None


def public_json(url):
    req = Request(url, headers={"User-Agent": "fcitx5-grid-installer/2"})
    with urlopen(req, timeout=20) as response:
        return json.loads(response.read(8 * 1024 * 1024))


def list_releases(use_gh):
    records = []
    for page in range(1, 11):
        endpoint = f"?per_page=30&page={page}"
        if use_gh:
            raw = gh_request(endpoint)
            if raw is None:
                return None
            data = json.loads(raw)
        else:
            data = public_json(API + endpoint)
        if not isinstance(data, list):
            raise ValueError("GitHub 返回了无效的发布列表")
        records.extend(data)
        if len(data) < 30:
            return records
    raise RuntimeError("发布页数超出限制，停止安装")


def releases(quiet=False):
    data = list_releases(True)
    if data is not None:
        if not quiet:
            print("已通过 GitHub CLI 查询稳定版本。")
        return data
    try:
        return list_releases(False)
    except HTTPError as exc:
        if exc.code not in (403, 429):
            raise
        print("GitHub API 限流，改用仓库发布索引，可能晚于最新版本。", file=sys.stderr)
        records = public_json(INDEX)
        if not isinstance(records, list) or not records:
            raise ValueError("无效的发布索引")
        return records


def newer(current, candidate):
    return current is None or version(candidate) > version(current)


def version(s):
    return tuple(map(int, re.split(r"[.-]", s)))


def compatible(system, filename):
    family, host = distro(system)
    match = FORMATS[family].fullmatch(filename)
    if not match or not MINIMUM[family] <= version(match[3]) <= host:
        return None
    return match.groups()


def latest(system, data):
    found = {}
    priority = {}
    for release in data:
        if release.get("draft") or release.get("prerelease"):
            continue
        for asset in release["assets"]:
            match = compatible(system, asset["name"])
            if not match or asset["state"] != "uploaded":
                continue
            name, v, target = match
            # Prefer the most recent stable package, then the closest build target.
            rank = (version(v), version(target))
            if name not in found or rank > priority[name]:
                priority[name] = rank
                found[name] = v, dict(asset, tag=release.get("tag_name", ""))
    return found
