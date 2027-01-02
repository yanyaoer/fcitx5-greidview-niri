# macOS 上的 HL 拼音

支持 macOS 13.3 及以上，Apple Silicon 和 Intel 分包。需要原生 Python 3.9+ 和命令行工具（含 lipo）。使用官方小企鹅的 WebPanel，无需 Linux Classic UI 补丁。

## 安装和升级

以下在线命令在维护者合入 `installer` 分支并发布 `macos-hl` 附件后可用。用普通用户运行，先保存未提交的输入并退出小企鹅。不要用 sudo。

```sh
curl -qfsSL https://raw.githubusercontent.com/yanyaoer/fcitx5-greidview-niri/installer/install_macos.py | python3 -
```

脚本先校验 HL 双包。如果缺少小企鹅，会下载并打开[官方原装版安装器](https://github.com/fcitx-contrib/fcitx5-macos-installer/blob/master/README.zh-CN.md)。按系统提示授权安装，完成后退出安装器，让脚本继续。首次安装主程序后请注销再登录，必要时到系统键盘设置添加小企鹅。以后同一条命令更新 HL，主程序由小企鹅自身更新。已有主程序需提供 Fcitx5Core ABI 7，推荐与构建 SDK 一致的 0.4.2。升级后重启小企鹅。

也可以在本地检出目录运行以下命令。已安装主程序时，使用本地包无需联网。

```sh
python3 install_macos.py --from-dir "$HOME/hl-release" --check
python3 install_macos.py --from-dir "$HOME/hl-release"
```

- `--check` 校验插件和升级计划，不启动主程序安装器，不写用户配置。重复安装会修复缺失或损坏的文件，拒绝降级。
- 首次安装在空 profile 中默认使用 HL，已有配置只向第一组追加 HL，保留原默认输入法。已存在 HL 时不重复添加。升级保留用户配置。
- 首次安装在 `~/.config/fcitx5/conf/webpanel.conf` 补齐横排、卷轴和自动展开的缺省值。遵循 `FCITX_CONFIG_HOME`。这些是全局设置，其他支持批量候选的输入法也会受到影响。官方默认为最多六列。已有显式设置优先，包括小企鹅此前保存的 `AutoExpand=False`。要强制启用请加 `--scroll`。要自行管理配置请加 `--plugin-only`，在小企鹅输入法组中手动添加 HL 拼音。
- 插件和词典位于 `~/Library/fcitx5`。可从插件管理器移除 HL。恢复卷轴偏好请在 WebPanel 设置中调整。

## 匿名统计

带正式接收地址的构建默认开启。每 100 次显式选词或取消汇总一次，24 小时最多尝试上传一批。只发送首选、第二到第五位、更后位置和取消四个计数。可从小企鹅设置中打开 HL 拼音配置，关闭匿名统计。安装时可传 `--no-metrics`，升级保留选择。运行中的输入法需要重启才能应用安装器写入的配置。详见[统计内容、保留期限和部署说明](telemetry/README.md)。

## 在可信 Mac 上本地构建

先按[桌面构建说明](desktop/README.md)设置 HL_SOURCE 和 HL_DICTIONARY。

需要 Xcode Command Line Tools、CMake 3.20+ 和 Python 3.9+。从本工作树根目录执行，路径可替换为任意外部本地目录。源项目须提供 CMake 目标 `hl_core`、公开头文件搜索路径和 `runtime.hpp`，前端通过 `HL_DEFAULT_DICT` 读取默认词典。可传入符合此接口的本地变体。不要把引擎源码、构建缓存、日志或调试符号放进公开仓库或公开 CI。

```sh
for arch in arm64 x86_64; do
  python3 build_macos.py --arch "$arch" --version 1.0.0 \
    --source "$HL_SOURCE" \
    --dictionary "$HL_DICTIONARY" \
    --output "$HOME/hl-release" || break
done
```

上面的示例构建离线版。启用统计时，先按部署说明配置 Worker，再为两种架构同时加上 `--metrics-url "https://<正式域名>/v1/mac/r4"`。接收端须先绑定独立的 MAC_DB。默认部署仅接收 Linux 汇总。不要把 OAuth 信息传给构建脚本。

版本号仅为示例。每次更新任一组件都应递增 X.Y.Z，并用同一版本、同一词典构建两个架构。脚本下载并校验[官方 0.4.2](https://github.com/fcitx/fcitx5-macos/releases/tag/0.4.2) 的 `Fcitx5-<arch>-dev.tar.bz2`，也可用 `--sdk 文件路径` 指定同一归档。SDK 解压在临时目录，不修改主程序。模块按 macOS bundle 链接，去除本地符号并做 ad hoc 签名，不使用签名身份。此签名和同源 SHA-256 只能帮助检测损坏，不能证明发布者身份。

使用工作树外的专用空目录。人工核对后，只发布以下三个归档及各自的 `.sha256`，合计六个附件，放在固定 GitHub Release 标签 `macos-hl` 下。脚本不会上传或创建 Release。

- `hlime-arm64.tar.bz2` 和 `hlime-x86_64.tar.bz2` 各含 `lib/fcitx5/libhlime.so` 与 `plugin/hlime.json`。
- `hlime-any.tar.bz2` 包含同一描述、插件和输入法配置、HL 词典与授权说明。两个架构会生成相同的数据包。

格式依据官方[打包脚本](https://github.com/fcitx-contrib/fcitx5-plugins/blob/master/scripts/install.sh)、[描述生成器](https://github.com/fcitx-contrib/fcitx5-plugins/blob/master/scripts/generate-descriptor.py)和[加载路径](https://github.com/fcitx/fcitx5-macos/blob/0.4.2/src/fcitx.cpp)。本插件用发行版本号填写两个版本字段，独立于官方插件更新目录。卷轴选项见 [WebPanel 配置](https://github.com/fcitx/fcitx5-macos/blob/0.4.2/webpanel/webpanel.h)和[展开条件](https://github.com/fcitx/fcitx5-macos/blob/0.4.2/webpanel/webpanel.cpp)。

## 验证

`python3 -B -m unittest discover -s tests` 可跨平台运行。单元测试使用模拟模块和词典，覆盖归档白名单、架构、版本、配置合并、升级和失败回滚。

发布前在两种架构的 Mac 上分别验收。先以 `--from-dir` 安装本机包，在文本编辑中选择 HL 拼音，输入 `shi`，确认卷轴自动展开、滚动后可点选第十个及更后的候选。更改卷轴设置，重启后安装更高版本，确认设置和原输入法组保留。再次运行 `--check` 应显示零个文件需更新。Linux 无法验证 Apple 链接、签名、输入法注册和实际候选窗。
