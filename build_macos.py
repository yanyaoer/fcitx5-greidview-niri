#!/usr/bin/env python3
"""Build from a local engine checkout. No source upload or CI required."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True
import install_macos as plugin

ROOT = Path(__file__).resolve().parent
SDK_HASH = {
    "arm64": "4196195e5d92cd127e5cc2a566df6856eae7a32b73d7512583ff2b7107b05025",
    "x86_64": "660390e62706605b5e4adbd8884084383ecd800028b1b4ea28c4e8977ffa3538",
}


def config(name, ver, metrics):
    template = ROOT / "desktop/fcitx" / (name + ".conf.in")
    return (template.read_text().replace("@version@", ver)
            .replace("@configurable@", str(metrics))
            .replace("@hl_icon@", "fcitx-pinyin").encode())


def package(out, arch, ver, module, dictionary, metrics=False):
    plugin.check_module(module, arch)
    if not dictionary.startswith(b"HLD1"):
        raise ValueError("需要 HLD1 词典")
    meta = json.dumps(plugin.descriptor(ver), sort_keys=True).encode()
    data = {
        plugin.DICT: dictionary,
        plugin.NOTICE: (ROOT / "packaging/HL-NOTICE").read_bytes(),
        plugin.ADDON: config("hlime-addon", ver, metrics),
        plugin.IM: config("hlime", ver, metrics),
    }
    out.mkdir(parents=True, exist_ok=True)
    for suffix, content in [(arch, {plugin.MODULE: module}), ("any", data)]:
        name = f"hlime-{suffix}.tar.bz2"
        archive = out / name
        # Only these in-memory bytes are eligible. Never walk the build tree.
        with tarfile.open(archive, "w:bz2") as tar:
            for path, blob in {**content, plugin.META: meta}.items():
                item = tarfile.TarInfo(path)
                item.size = len(blob)
                item.mode = 0o755 if path == plugin.MODULE else 0o644
                tar.addfile(item, io.BytesIO(blob))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        (out / (name + ".sha256")).write_text(f"{digest}  {name}\n")
    plugin.load_packages(out, arch)


def build(args, work):
    arch = args.arch
    sdk = args.sdk
    if not sdk:
        name = f"Fcitx5-{arch}-dev.tar.bz2"
        sdk = work / name
        plugin.download("https://github.com/fcitx/fcitx5-macos/releases/download/0.4.2/" + name, sdk)
    if hashlib.sha256(sdk.read_bytes()).hexdigest() != SDK_HASH[arch]:
        raise ValueError("官方 0.4.2 SDK SHA-256 校验失败")
    subprocess.run(["/usr/bin/tar", "-xjf", sdk, "-C", work], check=True)
    build_dir = work / "build"
    subprocess.run(["cmake", "-S", ROOT / "desktop", "-B", build_dir, "-DBUILD_TESTING=OFF",
                    f"-DHL_METRICS_URL={args.metrics_url}",
                    f"-DHL_SOURCE={args.source.resolve()}",
                    f"-DHL_DICTIONARY={args.dictionary.resolve()}",
                    f"-DSDK={work}/Fcitx5.app/Contents",
                    "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_OSX_DEPLOYMENT_TARGET=13.3",
                    f"-DCMAKE_OSX_ARCHITECTURES={arch}"],
                   check=True)
    subprocess.run(["cmake", "--build", build_dir, "--target", "hlime", "-j", "4"], check=True)
    module = build_dir / "libhlime.so"
    subprocess.run(["/usr/bin/strip", "-x", module], check=True)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", module], check=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", module], check=True)
    symbols = subprocess.check_output(["/usr/bin/nm", "-gU", module], text=True)
    if "_fcitx_addon_factory_instance" not in symbols:
        raise ValueError("未导出 Fcitx 插件工厂")
    deps = subprocess.check_output(["/usr/bin/otool", "-L", module], text=True)
    for line in deps.splitlines()[1:]:
        if not line.strip().startswith(("@rpath/libFcitx5", "/usr/lib/", "/System/Library/")):
            raise ValueError(f"发现非系统依赖：{line}")
    blob = module.read_bytes()
    if any(os.fsencode(p) in blob for p in (work, args.source.resolve(), ROOT)):
        raise ValueError("插件中残留构建路径")
    package(args.output, arch, args.version, blob, args.dictionary.read_bytes(), bool(args.metrics_url))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-url", default="", help="R4 Worker URL, omit for offline build")
    parser.add_argument("--source", required=True, type=Path, help="本地 HL C++ 项目根目录")
    parser.add_argument("--dictionary", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--version", required=True, help="X.Y.Z")
    parser.add_argument("--arch", choices=plugin.CPU, default=platform.machine())
    parser.add_argument("--sdk", type=Path, help="官方 0.4.2 dev.tar.bz2")
    args = parser.parse_args()
    if sys.platform != "darwin" or args.arch not in plugin.CPU:
        parser.error("正式构建需要 macOS、Xcode Command Line Tools 和 CMake")
    plugin.version(args.version)
    if not (args.source / "runtime.hpp").is_file() or not args.dictionary.is_file():
        parser.error("请检查本地源码目录和词典")
    if ROOT == args.output.resolve() or ROOT in args.output.resolve().parents:
        parser.error("发布目录必须在公开工作树以外")
    with tempfile.TemporaryDirectory() as tmp:
        build(args, Path(tmp))
    print("构建及双包校验完成", args.output)


if __name__ == "__main__":
    main()
