# Fcitx 5 Grid 1.1.0 · Fedora 43 / Ubuntu 24.04

六列卷轴候选窗默认展开。支持方向键换行、行内数字选词、空格上屏和鼠标选择。HL 拼音使用离线词典，提供全拼、简拼和邻键纠错。一次最多读取 120 个候选，普通分页仍按 9 项显示。

本轮使用 HL R4，增加自适应邻键纠错和全拼接简拼组合。候选区保留六列卷轴。更新检查遇到 GitHub API 限流会回退到仓库的发布索引。

## 统计设置

本版默认启用匿名统计，接收地址为 `https://ime.yadanhe.com/v1/linux/r4`。每批只汇总 100 次显式选词或取消，分为首位、第二到第五位、第五位之后和取消四组。7 天最多尝试一次，失败丢弃。不会发送输入内容、拼音、应用名或设备 ID。可在 HL 拼音设置中关闭，或在安装命令末尾把 `bash` 改为 `bash -s -- --no-metrics`。升级保留原偏好。也可以在 `~/.config/fcitx5-grid/conf/hlime.conf` 顶层设 `AnonymousMetrics=False` 并重启。详细说明见[统计与保留期限](https://github.com/yanyaoer/fcitx5-greidview-niri/blob/installer/telemetry/README.md)。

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

## 手动安装

适用于 x86_64。下载同一发行版的两个包到空目录，先安装后启动。主包提供基于 Fcitx 5.1.21 的独立运行环境和更新检查，算法包提供 HL 拼音与词典。

**Fedora 43**

```bash
sudo dnf install ./fcitx5-grid-1.1.0-1.fc43.x86_64.rpm ./fcitx5-algo-hl-1.1.0-1.fc43.x86_64.rpm
```

**Ubuntu 24.04**

```bash
sudo apt install ./fcitx5-grid_1.1.0-1ubuntu24.04_amd64.deb ./fcitx5-algo-hl_1.1.0-1ubuntu24.04_amd64.deb
```

两端都可在应用菜单选择「Fcitx 5 卷轴输入法」或运行：

```bash
fcitx5-grid -d
```

启动命令会接管当前用户的 Fcitx 5 会话。按 Ctrl+Space 切换输入法。全新配置首次启动且已安装算法包时会加入 HL 拼音。已有自定义配置不会被覆盖。独立配置在 `~/.config/fcitx5-grid`，程序在 `/opt/fcitx5-grid`。Niri 可用 `spawn-at-startup "/usr/bin/fcitx5-grid"` 替换原有输入法启动项。不要同时启动两个 Fcitx 实例。桌面环境仍需配置输入法前端及中文字体。

## 算法发现与更新

安装主包后，systemd 用户定时器在下次登录时自动启用；本次会话可执行：

```bash
systemctl --user daemon-reload
systemctl --user start fcitx5-grid-update.timer
fcitx5-grid-check
```

每天查询本仓库公开的稳定版本，发现新算法或更高版本时发送桌面通知。仅查询 Release 元数据，不上传输入内容，不自动下载或安装。无 systemd 用户会话时可手动运行检查。要停用检查，可创建 `~/.config/fcitx5-grid/no-update-check` 文件。新版本按同一方式使用系统包管理器安装，然后重新启动。

## 验证与限制

两套包均在对应发行版的隔离用户空间通过依赖解析和 Xvfb / D-Bus 输入测试，包括 `nihao` 上屏和滚动后选词。未在实体 Niri / Wayland 桌面验证。主程序使用相同的 Ubuntu 24.04 x86_64 构建产物。HL 分别链接 Fedora 和 Ubuntu 的 libcurl。软件包未签名，提供 SHA256SUMS。仅下载本机文件时可使用 `sha256sum --ignore-missing -c SHA256SUMS`。

`fcitx5-grid-1.1.0-source.tar.gz` 包含 Fcitx5、Yoga、Wayland 协议、卷轴补丁及打包脚本。HL 算法模块和词典单独以二进制形式分发。
