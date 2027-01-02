# HL Linux R4 候选统计

这个功能衡量用户选了第几个候选。仅在编译时提供正式地址的 HL 模块中默认开启。用户可以在 Fcitx5 的 HL 拼音设置里关闭“匿名统计选词位置和取消次数”，也可在安装时传入 `--no-metrics`。升级不改已有开关。关闭时清除内存计数并请求取消传输，已经发出的汇总无法按用户撤回。

## 数据边界

- 只统计显式选词（包括空格确认）及有输入时按 Escape 取消。密码、禁用和标为敏感的输入不参与。每 100 次形成一次汇总，进程退出丢弃未满批次。连续 24 小时最多尝试一次，失败不重发。限频在用户目录的 `.hlime-metrics-last` 中保存上次尝试时间。
- 客户端 POST 到 `/v1/linux/r4`，只含首位、2–5 位、更后位置和取消四个整数。例如 `{"first":80,"next4":10,"later":5,"cancel":5}`。不上传文本、拼音、按键序列、词典、应用名、设备 ID、时间戳、异常栈或调试日志。
- 请求到达 Cloudflare 时网络层可见来源 IP。Worker 不读取 IP，不启用 Workers Logs，也不保存请求或标识符。上线前检查账户级日志、Logpush、代理设置及 Drive 共享权限。仅允许必要人员访问。
- D1 按 UTC 日累加。每天 03:17 UTC 处理已结束日期，仅导出至少 5 批的日汇总，最多 2 天一轮。Google Drive 每日一个 JSON 文件，成功后删除对应 D1 行。小样本与失败数据超过 7 天清理。Drive 文件由目录所有者管理，建议 90 天后清理。
- 5 批不保证来自 5 个不同的人。公开端点无设备鉴权，使用 Cloudflare 每个边缘位置每分钟 6 次的共享限流。每日全局最多接受 500 批，超过后不再更新统计行。D1 仅保留今天与此前七天，按 UTC 日最多 8 行。限流发生在 Worker 内，已到达的请求仍占用账户调用额度。无法完全排除伪造统计。该样本偏向活跃用户和当天较早输入，仅适合作为改进线索。首位选择率不能视作考试准确率。

## 验证和部署

在本目录使用 Node.js 24 和 npm。

```sh
npm ci
./deploy.sh --dry-run
```

正式部署时先用 Wrangler 登录目标账户，或在部署机设置 Cloudflare 的环境授权。需要管理 Workers、D1、Cron 和 Workers Secrets 的权限，以及 ime.yadanhe.com 对应自定义域名的绑定权限。

运行 `./login.sh` 会按锁文件安装 Wrangler 并启动设备码登录，`./login.sh --browser` 用于有本地浏览器的机器。已登录时只需 `./login.sh --check`。不需要安装其他 Cloudflare CLI。

在 Google Cloud 中启用 Google Drive API，创建桌面应用类型的 OAuth 客户端，把下载的客户端文件放到仓库外。安装 uv 后可使用以下命令授权。远程操作时，从浏览器所在的电脑用 `ssh -L 8987:127.0.0.1:8987 部署机` 连接，保持会话打开，在该会话中运行脚本，按输出的链接在本地完成 Google 授权。

```sh
chmod 600 "$HOME/.config/hl/client.json"
./drive-login.py "$HOME/.config/hl/client.json"
```

脚本在 Google Drive 创建专用文件夹，并在部署机生成 `~/.config/hl/drive.json`，不会打印刷新令牌，也不会覆盖已有文件。

如果已经有授权，直接准备下面的配置即可。使用最小的 `drive.file` 权限和离线访问。使用该应用创建或通过 Google Picker 授权专用目录。持久运行前检查令牌有效期。禁止将 OAuth 配置放进仓库、应用包、客户端或日志。在仓库外准备权限 600 的 JSON，包含四个非空字符串字段 `CLIENT_ID`、`CLIENT_SECRET`、`REFRESH_TOKEN`、`FOLDER_ID`。

```sh
./login.sh --check
./deploy.sh --deploy "$HOME/.config/hl/drive.json"
```

脚本创建或复用 hl-linux-metrics 数据库，执行幂等建表，部署同名 Worker 与 Secrets。首次部署后，用独立测试环境和合成计数验证次日归档、权限与冲突重试。确认后将实际地址传给构建参数 `-DHL_METRICS_URL=https://ime.yadanhe.com/v1/linux/r4`。未提供地址时不编入上报模块。算法升级须同步增加版本路由和独立聚合维度，避免混算。

[Cloudflare 限流](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) · [Drive 访问范围](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Drive 上传](https://developers.google.com/workspace/drive/api/guides/manage-uploads)

## Linux 打包

对外发布时使用单独的 Fedora 和 Ubuntu HL 安装树，保留各发行版自己的 libcurl ABI。打包命令在仓库根目录执行，参数依次为 Fcitx 源码、主程序安装树、Ubuntu HL 安装树、输出目录和 Fedora HL 安装树。

```sh
bash packaging/pack.sh "$FCITX_SRC" "$GRID_STAGE" "$DEB_HL_STAGE" "$OUT" "$RPM_HL_STAGE"
```

两版应使用相同的算法、词典和接收地址。发布前对 RPM 做 DNF 依赖解析，对两种包运行真实输入回归。离线包没有统计模块，发布说明需注明差异。

## macOS 预留入口

Linux 接口使用 DB。只有显式绑定独立 D1 数据库 MAC_DB 并使用 schema.sql 建表后才接受 `/v1/mac/r4`，默认返回 404。两个平台共用边缘限流，分别汇总和归档，文件名含平台。当前部署仅为 Linux 配置 DB，未启用 macOS。启用前应重新核对整个账户的免费额度。

## 无 Google Drive 的本地归档

在已使用 Wrangler 登录并配置好 D1 的 Linux 用户会话中运行 `./install-export.sh`。如果部署目录与脚本不在同一处，传入部署目录的绝对路径。需要其中已有 local.jsonc 和 node_modules/.bin/wrangler。脚本安装用户级 systemd 服务和定时器，立即执行一次，之后按北京时间 02:15、08:15、14:15、20:15 同步。无需 Google 授权，不调用上报接口。

归档位于 `~/work/hl-ime-log/`，目录权限 700，文件权限 600。daily.csv 按 UTC 日保存批次和四档计数，REPORT.md 分析已结束的日期，sync.json 记录最近成功时间。仅执行只读查询，每次回读当天与前七天。按日期更新，已有历史在 D1 清理后继续保留。停机超过七天可能出现无法补回的日期。缺失日期不作插值。归档不含设备标识、输入串或 API 凭据。数据只供本机分析，勿提交仓库或公开报告。

```sh
systemctl --user list-timers hl-ime-export.timer
systemctl --user restart hl-ime-export.service
cat ~/work/hl-ime-log/REPORT.md
systemctl --user disable --now hl-ime-export.timer  # 暂停导出
```

定时同步失败时先检查 `./login.sh --check`。离线测试使用 `python3 -B -m unittest test_export_local`。
