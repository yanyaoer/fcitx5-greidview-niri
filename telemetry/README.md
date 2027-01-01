# HL macOS R4 候选统计

这个功能衡量用户选了第几个候选。仅在编译时提供正式地址的 HL 模块中默认开启。用户可以在 Fcitx5 的 HL 拼音设置里关闭“匿名统计选词位置和取消次数”，也可在安装时传入 `--no-metrics`。升级不改已有开关。关闭时清除内存计数并请求取消传输，已经发出的汇总无法按用户撤回。

## 数据边界

- 只统计显式选词（包括空格确认）及有输入时按 Escape 取消。密码、禁用和标为敏感的输入不参与。每 100 次形成一次汇总，进程退出丢弃未满批次。连续 24 小时最多尝试一次，失败不重发。限频在用户目录的 `.hlime-metrics-last` 中保存上次尝试时间。
- 客户端 POST 到 `/v1/mac/r4`，只含首位、2–5 位、更后位置和取消四个整数。例如 `{"first":80,"next4":10,"later":5,"cancel":5}`。不上传文本、拼音、按键序列、词典、应用名、设备 ID、时间戳、异常栈或调试日志。
- 请求到达 Cloudflare 时网络层可见来源 IP。Worker 不读取 IP，不启用 Workers Logs，也不保存请求或标识符。上线前检查账户级日志、Logpush、代理设置及 Drive 共享权限。仅允许必要人员访问。
- D1 按 UTC 日累加。每天 03:17 UTC 处理已结束日期，仅导出至少 5 批的日汇总，最多 4 天一轮。Google Drive 每日一个 JSON 文件，成功后删除对应 D1 行。小样本与失败数据超过 30 天清理。Drive 文件由目录所有者管理，建议 90 天后清理。
- 5 批不保证来自 5 个不同的人。公开端点无设备鉴权，使用 Cloudflare 每个边缘位置每分钟 60 次的共享限流。无法完全排除伪造统计。该样本偏向活跃用户和当天较早输入，仅适合作为改进线索。首位选择率不能视作考试准确率。

## 验证和部署

在本目录使用 Node.js 24 和 npm。

```sh
npm ci
./deploy.sh --dry-run
```

正式部署时先用 Wrangler 登录目标账户，或在部署机设置 Cloudflare 的环境授权。需要管理 Workers、D1、Cron 和 Workers Secrets 的权限，以及已启用的 workers.dev 子域。

为 Google Drive 建立专用 OAuth 客户端，使用最小的 `drive.file` 权限和离线访问。使用该应用创建或通过 Google Picker 授权专用目录。持久运行前检查令牌有效期。禁止将 OAuth 配置放进仓库、应用包、客户端或日志。在仓库外准备权限 600 的 JSON，包含四个非空字符串字段 `CLIENT_ID`、`CLIENT_SECRET`、`REFRESH_TOKEN`、`FOLDER_ID`。

```sh
./node_modules/.bin/wrangler login
./deploy.sh --deploy "$HOME/.config/hl/drive.json"
```

脚本创建或复用 hl-ime-metrics 数据库，执行幂等建表，部署同名 Worker 与 Secrets。首次部署后，用独立测试环境和合成计数验证次日归档、权限与冲突重试。确认后将实际地址以 `--metrics-url https://<worker-host>/v1/mac/r4` 传给两种架构的 build_macos.py，打包前确认使用同一 R4 源码、词典和接收地址。缺少地址时不编入上报模块。算法升级须同步增加版本路由和独立聚合维度，避免混算。

[Cloudflare 限流](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) · [Drive 访问范围](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Drive 上传](https://developers.google.com/workspace/drive/api/guides/manage-uploads)
