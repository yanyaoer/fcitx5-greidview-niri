# Fcitx5 桌面适配器

本仓库维护 Linux 和 macOS 的输入上下文、候选交互、可选统计、设置、安装与打包。算法和词典通过本机外部目录提供。不要将算法实现、词典或授权文件复制进本仓库。

## 构建 Linux 插件

使用 CMake 3.20+、C++20 和 Fcitx5 Core 5.1+ 开发包。外部算法工程提供 CMake 静态库目标 `hl_core` 和头文件 `runtime.hpp`。命令从仓库根目录运行。

```sh
export HL_SOURCE=/path/to/hl-core
export HL_DICTIONARY=/path/to/hl_dict.bin
work=$(mktemp -d)
cmake -S desktop -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
  -DHL_SOURCE="$HL_SOURCE" -DHL_DICTIONARY="$HL_DICTIONARY" \
  -DCMAKE_INSTALL_PREFIX=/opt/fcitx5-grid -DCMAKE_INSTALL_LIBDIR=lib
cmake --build "$work/build" --parallel
ctest --test-dir "$work/build" --output-on-failure
DESTDIR="$work/stage" cmake --install "$work/build" --strip
```

上面的命令生成离线模块，没有上报依赖。Linux R4 带统计构建需要 libcurl 开发包，在配置阶段传入 `-DHL_METRICS_URL=https://ime.yadanhe.com/v1/linux/r4`。切换构建模式时请使用新构建目录或显式清空该变量。按发行版分别链接 libcurl。使用 [打包脚本](../packaging/pack.sh) 将两个安装树封装成 RPM 和 DEB，参数见[打包说明](../telemetry/README.md#linux-打包)。[macOS 构建脚本](../MACOS.md) 调用同一个桌面 CMake 工程，并使用官方 WebPanel。

## 验证

- 在仓库根目录运行 `python3 -B -m unittest discover -s tests` 验证安装和更新。进入 telemetry 目录运行 `npm test` 验证服务端逻辑。
- CTest 覆盖选词、跨页选择、取消、敏感输入、平台接收地址和偏好保存。仅开启统计时编译传输模块与统计单元测试。
- 外部算法仓库可独立编译。适配器通过头文件调用算法，构建和安装不会改写算法目录，也不修改 Android 的应用、依赖或权限。

## DMS 深浅图标

Linux HL 包提供两个仅包含 `hlime` 的图标主题，其他图标继承 Adwaita 和 hicolor。使用 Adwaita 的 DMS 用户可在图标设置中启用按深浅模式切换，也可执行以下命令。设置影响当前用户的桌面图标主题，使用其他图标包时请先确认是否要切换。

```sh
dms ipc call settings set iconThemeLight HLime-Light
dms ipc call settings set iconThemeDark HLime-Dark
dms ipc call settings set iconThemePerMode true
```

安装包不改写用户设置。未启用主题切换时，hicolor 提供深底图标。要恢复 DMS 默认设置，关闭按模式切换并将两项图标主题设回 System Default。
