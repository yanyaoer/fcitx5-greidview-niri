#!/usr/bin/env bash
# Fcitx 5 Grid — use the same command to install and upgrade.
set -eu
install_grid() {
  if [[ ! -x /usr/bin/python3 ]] || ! command -v curl >/dev/null; then
    echo "需要 Python 3 和 curl。请先安装 python3 与 curl。" >&2
    return 1
  fi
  /usr/bin/python3 -I - "$@" <<'PYTHON'
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

REPO = "yanyaoer/fcitx5-greidview-niri"
API = "https://api.github.com/repos/" + REPO + "/releases"
BASE = Path("/opt/fcitx5-grid/share/versions")
PACKAGES = ("fcitx5-grid", "fcitx5-algo-hl")
NAME = r"fcitx5-(?:grid|algo-[a-z0-9][a-z0-9-]{0,47})"
VER = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}-[0-9]{1,6}"
FORMATS = {
    "fedora43": re.compile(rf"({NAME})-({VER})\.fc43\.x86_64\.rpm"),
    "ubuntu24.04": re.compile(rf"({NAME})_({VER})ubuntu24\.04_amd64\.deb"),
}


def detect():
    info = platform.freedesktop_os_release()
    system = info["ID"] + info["VERSION_ID"]
    if system not in FORMATS or platform.machine() != "x86_64":
        raise RuntimeError("仅支持 Fedora 43 和 Ubuntu 24.04 的 x86_64 版本")
    return system


def releases():
    for page in range(1, 11):
        req = Request(f"{API}?per_page=30&page={page}",
                      headers={"Accept": "application/vnd.github+json",
                               "User-Agent": "fcitx5-grid-installer/1"})
        with urlopen(req, timeout=20) as response:
            data = json.loads(response.read(8 * 1024 * 1024))
        if not isinstance(data, list):
            raise ValueError("GitHub 返回了无效的发布列表")
        yield from data
        if len(data) < 30:
            return
    raise RuntimeError("发布页数超出限制，停止安装")


def version(s):
    return tuple(map(int, re.split(r"[.-]", s)))


def latest(system, data):
    found = {}
    for release in data:
        if release["draft"] or release["prerelease"]:
            continue
        for asset in release["assets"]:
            match = FORMATS[system].fullmatch(asset["name"])
            if not match or asset["state"] != "uploaded":
                continue
            name, v = match.groups()
            if name not in found or version(v) > version(found[name][0]):
                found[name] = v, asset
    return found


def installed(system, pkg):
    if system == "fedora43":
        cmd = ["rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", pkg + ".x86_64"]
        suffix = ".fc43"
    else:
        cmd = ["dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", pkg + ":amd64"]
        suffix = "ubuntu24.04"
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode == 1 and not (BASE / (pkg + ".version")).exists():
        return None
    p.check_returncode()
    raw = p.stdout.strip()
    if system == "ubuntu24.04":
        status, raw = raw.split(" ", 1)
        if status in ("not-installed", "config-files"):
            return None
        if status != "installed":
            raise RuntimeError(f"{pkg} 未完成配置，请先修复 dpkg 状态")
    if not raw.endswith(suffix) or not re.fullmatch(VER, raw[:-len(suffix)]):
        raise RuntimeError(f"{pkg} 的版本 {raw} 不属于当前发布渠道，停止自动替换")
    return raw[:-len(suffix)]


def plan(system, assets):
    names = list(PACKAGES)
    names.extend(sorted(p.stem for p in BASE.glob("fcitx5-algo-*.version")
                        if p.stem not in names and p.stem in assets))
    todo = []
    for pkg in names:
        current = installed(system, pkg)
        if pkg not in assets:
            if current:
                print(f"{pkg} 保留已装版本 {current}，未找到兼容更新。")
                continue
            raise RuntimeError(f"没有找到 {pkg} 的稳定版本")
        v, asset = assets[pkg]
        if current and version(current) >= version(v):
            print(f"{pkg} {current} 已安装，跳过。")
        else:
            print(f"{pkg}  {current or '未安装'} → {v}")
            todo.append((pkg, v, asset))
    return todo


def fetch(system, item, directory):
    pkg, v, asset = item
    name, size, ident = asset["name"], asset["size"], asset["id"]
    digest = asset.get("digest") or ""
    if (not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or
            not isinstance(ident, int) or not 0 < size <= 512 * 1024 * 1024):
        raise RuntimeError(f"{name} 缺少有效的 SHA-256 或附件信息")
    path = directory / name
    print(f"下载并校验 {name} …", flush=True)
    subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--connect-timeout", "15", "--max-time", "1800", "--retry", "2",
                    "--speed-limit", "1024", "--speed-time", "60",
                    "--max-filesize", str(size), "-H", "Accept: application/octet-stream",
                    "-o", path, f"{API}/assets/{ident}"], check=True)
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    if path.stat().st_size != size or "sha256:" + h.hexdigest() != digest:
        raise RuntimeError(f"{name} 文件校验失败，停止安装")
    if system == "fedora43":
        fields = subprocess.check_output(
            ["rpm", "-qp", "--qf", "%{NAME} %{VERSION}-%{RELEASE} %{ARCH}", path], text=True)
        expected = f"{pkg} {v}.fc43 x86_64"
    else:
        fields = " ".join(subprocess.check_output(
            ["dpkg-deb", "-f", path, key], text=True).strip()
            for key in ("Package", "Version", "Architecture"))
        expected = f"{pkg} {v}ubuntu24.04 amd64"
    if fields != expected:
        raise RuntimeError(f"{name} 包名、架构或版本不匹配")
    path.chmod(0o644)
    return path


def install(system, todo):
    with tempfile.TemporaryDirectory(prefix="fcitx5-grid-", dir="/tmp") as tmp:
        directory = Path(tmp)
        with ThreadPoolExecutor(max_workers=2) as workers:
            files = list(workers.map(lambda item: fetch(system, item, directory), todo))
        # APT reads local packages as _apt. Only the installer may modify the directory.
        directory.chmod(0o711)
        cmd = ["dnf", "-y", "install"] if system == "fedora43" else ["apt-get", "-y", "--no-remove", "install"]
        if os.geteuid() != 0:
            cmd = ["sudo", "--"] + cmd
        subprocess.run(cmd + files, check=True)
    for pkg, wanted, _ in todo:
        if installed(system, pkg) != wanted:
            raise RuntimeError(f"{pkg} 安装后版本核对失败")


def activate(changed):
    if os.geteuid() == 0 or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("请在桌面会话中以普通用户运行 fcitx5-grid -d。")
        return
    if shutil.which("systemctl"):
        for op in (["daemon-reload"], ["start", "fcitx5-grid-update.timer"]):
            if subprocess.run(["systemctl", "--user", *op]).returncode:
                print("本次未能启动更新定时器，可手动运行 fcitx5-grid-check。", file=sys.stderr)
                break
    if changed:
        subprocess.run(["/usr/bin/fcitx5-grid", "-d"], check=True)
        print("已启动卷轴输入法。按 Ctrl+Space 切换。")
    else:
        print("未重启会话。如需启动请运行 fcitx5-grid -d。")


def main():
    parser = argparse.ArgumentParser(description="一键安装或升级 Fcitx 5 Grid 和 HL 拼音")
    parser.add_argument("--check", action="store_true", help="仅展示计划，不下载软件包")
    parser.add_argument("--no-start", action="store_true", help="安装后不启动输入法和定时器")
    args = parser.parse_args()
    system = detect()
    todo = plan(system, latest(system, releases()))
    if args.check:
        return
    if todo:
        install(system, todo)
        print("安装及版本校验完成。")
    if not args.no_start:
        activate(bool(todo))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"操作失败：{error}", file=sys.stderr)
        sys.exit(1)
PYTHON
}
install_grid "$@"
