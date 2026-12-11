# 配置说明

> **设计原则：尽量不写环境变量。** 除少数非机密运行参数外，所有配置（含 bot token、api 凭据、
> 访问白名单）都在**应用设置界面**完成，并**持久化**在 `/data` 的数据库中。

## 1. 配置来源与优先级

```
首次:   环境变量(完整凭据) ──一次性导入──► 数据库
运行:   数据库为准（设置界面读写，热生效）
调试:   TGV_FORCE_ENV=1 时环境变量强制覆盖（默认关闭，计划）
```

- 不再要求 `.env` 提供 `BOT_TOKEN/API_ID/API_HASH/WEB_PASSWORD`。
- 机密（bot token、api_hash、管理员密码哈希）用 **Fernet** 加密，密钥 `/data/encryption.key`。
- 首次启动为 `setup` 模式，仅开放 `/setup`（一次性令牌保护）。

## 2. 可选的运行期环境变量（`.env`，非机密）

| 变量 | 默认 | 说明 |
|---|---|---|
| `TGV_DATA_DIR` | `/data` | 数据根目录（数据库、媒体、密钥、备份） |
| `TGV_TZ` | `UTC` | 展示时区 |
| `TGV_LOG_LEVEL` | `INFO` | 日志级别 |

> 这些都可留空使用默认值。机密一律走设置界面。

### 2.1 可选 `config.yaml`（非机密）

优先级：**`TGV_*` 环境变量 > `config.yaml` > 默认值**。支持的嵌套键：

- `app.timezone`、`app.data_dir`、`app.secret_key`
- `database.sqlite_path`（数据库固定为 SQLite，无类型/URL 切换）
- `bot.token`、`bot.api_base`、`bot_api.api_id`、`bot_api.api_hash`
- `media.max_file_size_mb`、`media.thumb_max_px`、`media.sticker_format`
- `logging.level`

未列出的键会被忽略；示例见 `config/config.example.yaml`（不含 `${ENV}` 插值，机密请用设置界面或 `TGV_*`）。

## 3. 自动化导入（已实现）

CI/脚本部署时，可在首次启动时用环境变量一次性导入（导入后以数据库为准）。
**必须同时提供**以下 4 项，否则自动回退 `/setup` 向导：

```ini
TGV_BOT_TOKEN=...
TGV_API_ID=...
TGV_API_HASH=...
TGV_WEB_PASSWORD=...
# 可选：TGV_WEB_USERNAME=admin、TGV_ACCESS_MODE、TGV_LANGUAGE、TGV_ADMIN_TG_ID
```

- 已引导后不会再次导入/覆盖。
- 导入后删除 `SETUP_TOKEN`；仍建议首次登录后修改密码。
- `TGV_FORCE_ENV=1` 强制覆盖仍为计划项。

## 4. 应用设置界面（与当前 UI 对齐）

当前设置界面 `/settings` 包含：

| Tab | 内容 |
|---|---|
| 常规 | 语言（中文/English）、时区（预设选择）、主题（system/dark/light）、分页、单文件上限（0=不额外限制，仍受 2000MB 限制） |
| Telegram | Bot Token、api_id/api_hash（Local Bot API）、代理 URL、连接测试、Web Push（HTTPS/localhost） |
| 媒体 | 单文件上限、缩略图尺寸、贴纸格式、下载/转码并发、磁盘配额、临时文件 TTL |
| 存储备份 | 用量、立即/定时备份、保留数、设置导出/导入 |
| 关于 | 版本、许可证、Python/SQLite、DB 路径 |

访问控制与任务**不是**设置页内的 Tab，而是独立页面：

| 页面 | 内容 |
|---|---|
| `/access` | 访问模式、白名单规则、待审批、审计日志、管理员 Telegram ID（`admin_tg_id`）、入库限流（`ingest_rate_per_min`） |
| `/jobs` | 队列状态、失败重试 |

> 设置导出/导入仅包含非机密 settings；代理与 bot 凭据不回显、不导出。

> 本产品**仅 Bot 身份（单 Bot）**：没有个人号/MTProto 登录；`api_id/api_hash` 只用于自建 Local Bot API。
> 同一时间仅运行一个 Bot；可在设置中更换 Bot Token / API 凭据（热重启 bot-api，历史归档保留，新消息由新 Bot 接收）。
> 管理员需在「访问控制」页填写 `admin_tg_id`（绑定后给 bot 发 `/start` 可确认）；
> 否则管理员入库放行与 bot 命令/内联审批不可用。

### 4.1 应用内代理

设置页 Telegram 区块可填写代理 URL（`socks4://`、`socks5://`、`socks5h://`、`http://`、`https://`，可带账号密码），
保存后热重启 bot-api。实现方式为 `proxychains4` 包裹 bot-api，仅 **Telegram 出站** 走代理；
应用↔`127.0.0.1` 本地通信直连。运行镜像需有 `proxychains4`，否则保存会被拒绝。
该方案依赖 LD_PRELOAD，属实验性；真实连接/性能需实机确认，更稳的是网络层 VPN 或就近部署。

## 5. 数据库

### 仅 SQLite（零配置）

数据库固定为 SQLite，数据在 `/data/db/tgvault.db`，WAL 模式；无需额外配置，不提供切库开关或外部数据库连接串。
Docker 部署下无需额外数据库服务。

> **仅 SQLite**：不再支持也不测试其它数据库。

## 6. 访问控制（白名单）

在独立页面 **`/access`（访问控制）** 配置，无需改环境变量：

- **访问模式**：`personal`（仅管理员）/ `allowlist`（白名单）/ `open`（全部允许，谨慎）。
- **待审批**：未知用户/频道/群组首次触发时进入列表，可「允许 / 拒绝」。
- **规则**：按 `user/chat/channel/group` + `ingest/sync` 维度管理，可新增/删除（搜索/批量删除为计划）。
- **管理命令**（bot，管理员可用）：`/allow @user`、`/allow <chat_id>`、`/deny ...`、
  `/pending`、`/rules`、`/mode personal|allowlist|open`。
- **审计日志**：记录所有放行/拒绝/设置变更。

详见 `docs/11-settings-and-access.md`。

## 7. 配置校验与查看

```bash
docker compose exec tgvault tgvault config check    # 离线校验
docker compose exec tgvault tgvault config show     # 脱敏后的生效配置
```

## 8. 持久化

- 唯一必需挂载：`./data:/data`。
- 升级/重建容器后，设置、白名单、会话、媒体保持不变。
- 备份必须包含 `encryption.key`；缺失将无法解密机密与会话。
