# fcitx5-greidview-niri

给 Fedora 上的 Fcitx5 Classic UI 加一个适合 Niri 的卷轴候选窗。支持提供批量候选的引擎。发布包可单独安装 HL 拼音。

A scrollable Classic UI candidate grid for Fcitx5 on Fedora and Niri. [Install the release packages](RELEASE.md) or build the Classic UI patch for Fcitx 5.1.21.

[下载 RPM / DEB](https://github.com/yanyaoer/fcitx5-greidview-niri/releases/latest) · [安装、启动和更新](RELEASE.md)

下方旧版手动安装步骤仅供源码构建用户使用，安装发布包后请直接运行 `fcitx5-grid -d`。

![长句自动换行和六列候选](screenshots/wrapped-candidate.png)

![高亮行的六个数字快捷键](screenshots/active-row.png)

*截图来自隔离的 X11 测试会话，词条来自临时测试词表。*

## 桌面开发

Linux 和 macOS 使用同一份 [Fcitx5 适配器与统计代码](desktop/README.md)。[Linux 安装](RELEASE.md) · [macOS 构建与安装脚本](MACOS.md) · [Worker 和归档](telemetry/README.md)。macOS 尚未发布。

## Linux R4 的可选统计

配置正式上报地址的版本默认开启统计，普通离线构建不包含上报模块。统计只发送四档选词与取消的合计数，24 小时最多一批。可以在 HL 拼音设置中关闭，或给安装命令末尾的 `bash` 加 `-s -- --no-metrics`，该偏好跨升级保留。[统计内容与部署](telemetry/README.md)

## 一键安装 / 升级

Fedora 43+ 和 Ubuntu 24.04+ 的 x86_64 桌面可用同一条命令。请使用普通用户执行。需要 curl、Python 3 和 sudo。

```bash
curl -fsSL https://raw.githubusercontent.com/yanyaoer/fcitx5-greidview-niri/installer/install.sh | bash
```

首次安装主程序和 HL 拼音，以后只升级有新版本的主包、HL 和已安装的其他算法包。安装器从本仓库选择同一发行版系列、构建目标不高于本机的最新稳定包，同版本优先匹配本机。较新系统会复用旧目标包，实际兼容性由本机依赖与运行库决定。安装器校验 SHA-256、包名、架构和版本，然后使用 DNF 或 APT 安装。不会降级。安装或升级后，在图形会话启动卷轴输入法，接管当前 Fcitx 实例。不会改写已有的卷轴配置或 Niri 启动项。

遇到 GitHub 匿名限流时，先用普通用户执行 `gh auth login --hostname github.com`。已登录时直接运行上面的命令，无需复制令牌。安装器优先用 `gh api` 获取版本和下载附件，支持 gh 钥匙串或其环境变量。命令本身不要加 sudo，安装软件包时会单独申请权限。没有可用的 gh 时先尝试公开 API，遇到 403 或 429 会读取本仓库的备用发布索引。备用索引可能滞后。

想先审阅脚本，可下载附件 `install.sh` 和 `install.sh.sha256`，再执行：

```bash
sha256sum -c install.sh.sha256
bash install.sh --check     # 仅查看安装或升级计划
bash install.sh --no-start  # 安装或升级，不切换输入法
```

## 行为

- 本分支构建的卷轴候选窗默认跟随系统深浅模式切换背景、文字和高亮颜色。已有的主题偏好会保留。使用发行包时，可在 `~/.config/fcitx5-grid/conf/classicui.conf` 中设置 `UseDarkTheme=True` 开启跟随，设为 `False` 关闭，重启卷轴输入法后生效。
- 卷轴默认展开。候选区按内容增高，最多六个基准行高，每行最多六项。长句可以换行，并且只占一个序号。
- 候选字号为 32 磅。列宽按字体实测宽度计算。短词按列排布，长词可占多列。
- 四个方向键移动高亮。数字键选择高亮所在行的对应候选；换行后从 1 编号。空格上屏高亮项，也可以用鼠标点击。
- 候选窗即刻增高，大幅收缩延迟约 180 毫秒。达到高度上限后，当前组字期间的一行以内高度回落会暂时保留，以减少在屏幕边缘反复翻转。Niri 仍负责原生 Wayland 候选窗的定位。

## 在 Fedora 43 上构建

这个补丁以 Fcitx5 **5.1.21** 为基准。用与已安装的 Fcitx5 对应的源码构建 Classic UI，升级 Fcitx5 后先确认补丁和插件的兼容性。

```bash
rpm -q fcitx5
sudo dnf install git gcc-c++ cmake ninja-build extra-cmake-modules gettext \
  patchelf wayland-devel wayland-protocols-devel plasma-wayland-protocols-devel \
  cairo-devel pango-devel glib2-devel gdk-pixbuf2-devel libxcb-devel \
  xcb-util-devel xcb-util-wm-devel xcb-util-keysyms-devel xcb-imdkit-devel \
  libxkbfile-devel libxkbcommon-devel libxkbcommon-x11-devel expat-devel \
  libuuid-devel systemd-devel json-devel iso-codes-devel \
  xkeyboard-config-devel dbus-devel

patch_file="$PWD/fcitx5-5.1.21-classicui-candidate-grid.patch"
git clone --depth 1 --branch 5.1.21 --recurse-submodules \
  https://github.com/fcitx/fcitx5.git fcitx5-5.1.21
cd fcitx5-5.1.21
git apply --check "$patch_file"
git apply "$patch_file"

cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
  -DCMAKE_INSTALL_LIBDIR="$(rpm --eval '%{_lib}')" \
  -DENABLE_TEST=OFF -DENABLE_TESTING_ADDONS=OFF \
  -DENABLE_ENCHANT=OFF -DENABLE_EMOJI=OFF -DBUILD_SPELL_DICT=OFF
cmake --build build --target classicui --parallel
```

## 启用

将这个选项添加到 `~/.config/fcitx5/conf/classicui.conf` 开头。若已有同名选项，改掉现有值即可。

```ini
ExpandableCandidates=True
```

从构建目录的上一级（Fcitx5 源码根目录）安装到用户目录，然后重启输入法。

```bash
addon_dir="$HOME/.local/lib/fcitx5-grid/5.1.21"
system_addon_dir="$(rpm --eval '%{_libdir}')/fcitx5"
install -Dm755 build/bin/libclassicui.so "$addon_dir/libclassicui.so"
patchelf --remove-rpath "$addon_dir/libclassicui.so"
FCITX_ADDON_DIRS="$addon_dir:$system_addon_dir" fcitx5 -r -d -u classicui
```

如需随 Niri 登录加载，在 `~/.config/niri/config.kdl` 中把原有的 Fcitx5 启动项改为下面这条。如果此前没有启动项，则添加这一条。将 `/home/USER` 替换为你的主目录，系统插件目录用上一步的实际值。

```kdl
spawn-at-startup "env" "FCITX_ADDON_DIRS=/home/USER/.local/lib/fcitx5-grid/5.1.21:/usr/lib64/fcitx5" "/usr/bin/fcitx5" "-r" "-u" "classicui"
```

如果也会通过应用启动器直接运行 `fcitx5`，可将相同的 `FCITX_ADDON_DIRS` 写入 Niri 的 `environment { … }` 块，让启动器继承插件路径。

要恢复系统候选窗，将 `ExpandableCandidates` 改为 `False`，去掉上面添加的启动环境设置，再执行 `env -u FCITX_ADDON_DIRS fcitx5 -r -d`。

## 发布和更新约定

发布主包使用 `fcitx5-grid`，可独立增量发布的输入引擎使用 `fcitx5-algo-<id>`。每个包在 `/opt/fcitx5-grid/share/versions/<包名>.version` 写入 `主.次.修订-构建号`，换二进制或词典必须提升版本。检查程序扫描最近 300 个稳定及预发布条目中的稳定版本，按平台和包名去重。使用以下命名格式：

- `fcitx5-algo-hl-1.0.0-1.fc43.x86_64.rpm`
- `fcitx5-algo-hl_1.0.0-1ubuntu24.04_amd64.deb`

使用 `python3 -B -m unittest discover -s tests` 检查版本比较、跨平台过滤和通知逻辑。检查器只提示用户前往 Releases 获取新包，不会自动加载第三方代码。

发布构建使用 [Fcitx5 5.1.21](https://github.com/fcitx/fcitx5/tree/1319952f284eae17a36cba9e800843ca61a163c1)、其固定的 Yoga 子模块和 [Wayland Protocols 1.46](https://github.com/wayland-mirror/wayland-protocols/tree/6141e1154303dadd5c3e480bc4a16e26f1dcb2af)。解压完整源码归档后，运行 `bash packaging/build-grid.sh fcitx5 wayland-protocols out`。需要 C++20、CMake、Ninja 和下述图形开发依赖。主包安装树生成在 `out/stage`。打包时另行提供已授权的 HL 安装树，执行 `bash packaging/pack.sh fcitx5 out/stage /path/to/hl-stage dist`，需要 rpmbuild 和 dpkg-deb。主程序和 HL 使用独立的包版本。

## 来源与许可

补丁基于 [Fcitx5 5.1.21](https://github.com/fcitx/fcitx5/tree/5.1.21) 的 Classic UI，卷轴交互参考 [Fcitx5 WebView](https://github.com/fcitx-contrib/fcitx5-webview/blob/1c833c28c9292e384c4c2beb87bfd5b7fdd6d094/page/scroll.ts)。补丁采用 [LGPL-2.1-or-later](LICENSE)。


维护者发布新包时同步更新 installer 分支的 `release-index.json`。只写已发布稳定版的 tag_name、draft、prerelease 和安装包元数据（id、name、size、digest、state）。保留各发行版和各独立算法的最新可用版本，不包含登录信息。

## Linux 发布工具维护

安装器与客户端检查器共用 `packaging/linux_release.py`。两者按当前系统版本选取兼容包，优先使用已登录的 GitHub CLI，未登录时使用公开 API，遇到 403 或 429 回退至发布索引。检查器只通知。安装器默认安装主程序和 HL，其余算法仅升级已安装项。

修改共享代码或 `packaging/install.sh.in` 后运行以下命令。仓库中的 `install.sh` 是自包含产物，首次安装时无需额外下载 Python 模块。

```bash
python3 tools/render_installer.py
python3 tools/render_installer.py --check
python3 -B -m unittest discover -s tests
```

`packaging/pack.sh` 负责打包，将共享模块和检查器一起装入 `/opt/fcitx5-grid/libexec`。发布时通过 `GRID_VERSION` 和 `GRID_REVISION` 指定版本和修订号。
