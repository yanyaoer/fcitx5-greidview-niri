#!/usr/bin/env python3
"""Standalone, user-local installer for the HL Fcitx5 macOS plugin."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import tarfile
import tempfile

RELEASE = "https://github.com/yanyaoer/fcitx5-greidview-niri/releases/download/macos-hl"
HOST = Path("/Library/Input Methods/Fcitx5.app/Contents")
INSTALLER = ("https://github.com/fcitx-contrib/fcitx5-macos-installer/"
             "releases/download/latest/Fcitx5Installer.zip")
CPU = {"arm64": 0x100000c, "x86_64": 0x1000007}
MODULE = "lib/fcitx5/libhlime.so"
DICT = "share/hlime/hl_dict.bin"
ADDON = "share/fcitx5/addon/hlime.conf"
IM = "share/fcitx5/inputmethod/hlime.conf"
NOTICE = "share/hlime/HL-NOTICE"
META = "plugin/hlime.json"
DATA = (DICT, ADDON, IM, NOTICE)


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("无效的 HL 版本号")
    return tuple(map(int, value.split(".")))


def descriptor(ver):
    version(ver)
    return {"files": sorted((MODULE,) + DATA), "version": ver, "data_version": ver,
            "input_methods": ["hlime"]}


def download(url, dest):
    subprocess.run(["/usr/bin/curl", "-q", "-fsSL", "--proto", "=https",
                    "--retry", "3", "-o", str(dest), url], check=True)


def check_module(blob, arch):
    if (blob[:8] != struct.pack("<II", 0xfeedfacf, CPU[arch])
            or blob[12:16] != struct.pack("<I", 8)):  # MH_BUNDLE
        raise ValueError("插件不是对应架构的 Mach-O 文件")


def load_packages(directory, arch, remote=False):
    files = {}
    for suffix, paths in [(arch, (MODULE, META)), ("any", DATA + (META,))]:
        name = f"hlime-{suffix}.tar.bz2"
        archive = directory / name
        digest = directory / (name + ".sha256")
        if remote:
            download(f"{RELEASE}/{digest.name}", digest)
            download(f"{RELEASE}/{name}", archive)
        if digest.read_text().split() != [hashlib.sha256(archive.read_bytes()).hexdigest(), name]:
            raise ValueError(f"{name} SHA-256 校验失败")
        # Never extract member paths or links to the filesystem.
        with tarfile.open(archive, "r:bz2") as tar:
            remaining = set(paths)
            for member in tar:
                if (not member.isfile() or member.name not in remaining
                        or member.size > 128 * 1024 * 1024):
                    raise ValueError(f"{name} 包含异常文件")
                remaining.remove(member.name)
                blob = tar.extractfile(member).read()
                if member.name in files and files[member.name] != blob:
                    raise ValueError("原生包与数据包版本不一致")
                files[member.name] = blob
            if remaining:
                raise ValueError(f"{name} 缺少文件")
    meta = json.loads(files[META])
    if not isinstance(meta, dict) or meta != descriptor(meta.get("version")):
        raise ValueError("无效的插件描述")
    check_module(files[MODULE], arch)
    if not files[DICT].startswith(b"HLD1"):
        raise ValueError("词典格式错误")
    return files, meta["version"]


def configure(text, force=False):
    lines = text.splitlines()
    for section, defaults in [
        ("Typography", {"Layout": "Horizontal", "WritingMode": "Horizontal top-bottom"}),
        ("ScrollMode", {"EnableScroll": "True", "AutoExpand": "True"}),
    ]:
        header = f"[{section}]"
        if not any(line.strip() == header for line in lines):
            lines.extend(["", header])
        start = next(i for i, line in enumerate(lines) if line.strip() == header) + 1
        end = next((i for i in range(start, len(lines))
                    if lines[i].strip().startswith("[")), len(lines))
        for i in range(start, end):
            key = lines[i].partition("=")[0].strip()
            if key in defaults:
                value = defaults.pop(key)
                if force:
                    lines[i] = f"{key}={value}"
        lines[end:end] = [f"{k}={v}" for k, v in defaults.items()]
    return "\n".join(lines) + "\n"


def add_method(text):
    if not text.strip():
        return ("[Groups/0]\nName=Default\nDefault Layout=us\nDefaultIM=hlime\n\n"
                "[Groups/0/Items/0]\nName=hlime\nLayout=\n\n[GroupOrder]\n0=Default\n")
    if re.search(r"(?m)^Name[ \t]*=[ \t]*hlime\s*$", text):
        return text
    if not re.search(r"(?m)^\[Groups/0\]\s*$", text):
        raise ValueError("无法识别已有 profile，请用 --plugin-only 并手动添加 HL 拼音")
    items = re.findall(r"(?m)^\[Groups/0/Items/([0-9]+)\]", text)
    index = max(map(int, items), default=-1) + 1
    return text.rstrip() + f"\n\n[Groups/0/Items/{index}]\nName=hlime\nLayout=\n"


def replace(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        stage = Path(tmp.name)
        try:
            tmp.write(blob)
            tmp.close()
            mode = 0o755 if path.name == "libhlime.so" else 0o600
            stage.chmod(path.stat().st_mode & 0o777 if path.exists() else mode)
            stage.replace(path)
        finally:
            stage.unlink(missing_ok=True)


def install(prefix, config, files, ver, force=False, plugin_only=False, check=False, no_metrics=False):
    marker = prefix / META
    old = json.loads(marker.read_bytes())["version"] if marker.exists() else None
    if old is not None and version(old) > version(ver):
        raise ValueError(f"拒绝降级 HL {old} → {ver}")
    changes = {prefix / k: v for k, v in files.items() if k != META}
    if not plugin_only:
        for path, edit in [(config / "conf/webpanel.conf", lambda s: configure(s, force)),
                           (config / "profile", add_method)]:
            if old is None or (force and path.name == "webpanel.conf"):
                changes[path.resolve()] = edit(path.read_text() if path.exists() else "").encode()
    if b"Configurable=True" in files[ADDON]:
        settings = config / "conf/hlime.conf"
        current = settings.read_text() if settings.exists() else ""
        if no_metrics:
            lines = [line for line in current.splitlines()
                     if line.partition("=")[0].strip() != "AnonymousMetrics"]
            changes[settings] = ("AnonymousMetrics=False\n" + "\n".join(lines)).encode()
        disabled = no_metrics or re.search(r"(?im)^\s*AnonymousMetrics\s*=\s*(false|0)\s*$", current)
        print("HL 匿名统计已关闭" if disabled else
              "HL 匿名统计默认开启。仅上报选词位置与取消的汇总，每 24 小时最多一次。"
              "在 HL 拼音设置关闭，或使用 --no-metrics。")
    changes[marker] = files[META]
    previous = {p: p.read_bytes() if p.exists() else None for p in changes}
    pending = [p for p in changes if changes[p] != previous[p]]
    print(f"HL {old or '未安装'} → {ver}，需更新 {len(pending)} 个文件")
    if check:
        return
    written = []
    try:
        for path in pending:
            replace(path, changes[path])
            written.append(path)
    except BaseException:
        for path in reversed(written):
            if previous[path] is None:
                path.unlink()
            else:
                replace(path, previous[path])
        raise


def ensure_host(work, arch):
    exe = HOST / "MacOS/Fcitx5"
    if not exe.exists():
        print("请在官方安装器中完成安装并退出。", flush=True)
        download(INSTALLER, work / "host.zip")
        subprocess.run(["/usr/bin/ditto", "-xk", work / "host.zip", work], check=True)
        subprocess.run(["/usr/bin/open", "-W", work / "Fcitx5Installer.app"], check=True)
    if not exe.exists() or not (HOST / "lib/libFcitx5Core.7.dylib").exists():
        raise ValueError("请先安装或更新官方 Fcitx5 macOS")
    subprocess.run(["/usr/bin/lipo", exe, "-verify_arch", arch], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-dir", type=Path, help="本地发布包目录")
    parser.add_argument("--no-metrics", action="store_true", help="关闭 HL 匿名统计")
    parser.add_argument("--check", action="store_true", help="只验证插件并显示计划")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scroll", action="store_true", help="覆盖卷轴、自动展开和横排选项")
    mode.add_argument("--plugin-only", action="store_true", help="保留所有配置")
    args = parser.parse_args()
    arch = platform.machine()
    if sys.platform != "darwin" or arch not in CPU or os.getuid() == 0:
        parser.error("请使用 macOS 普通用户运行")
    if tuple(map(int, platform.mac_ver()[0].split(".")[:2])) < (13, 3):
        parser.error("需要 macOS 13.3 或更新版本")
    transp = subprocess.run(["/usr/sbin/sysctl", "-in", "sysctl.proc_translated"],
                            capture_output=True, text=True)
    if transp.stdout.strip() == "1":
        parser.error("请在原生 arm64 终端中使用原生 Python")
    home = Path.home()
    config = Path(os.getenv("FCITX_CONFIG_HOME") or home / ".config/fcitx5")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        files, ver = load_packages(args.from_dir or work, arch, args.from_dir is None)
        module = work / "libhlime.so"
        module.write_bytes(files[MODULE])
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", module], check=True)
        if not args.check:
            ensure_host(work, arch)
        install(home / "Library/fcitx5", config, files, ver, args.scroll,
                args.plugin_only, args.check, args.no_metrics)
    if not args.check:
        print("安装完成。请重启小企鹅并选择 HL 拼音。首次安装主程序请注销后重新登录。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as e:
        sys.exit(f"安装失败：{e}")
