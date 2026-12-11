# 11 · 设置中心与访问控制（白名单）

> 目标：**镜像搭建时尽量不写环境变量**；bot token、api 凭据、管理员、访问白名单等**全部在应用设置界面
> 配置**，配置与密钥**持久化**在 `/data` 中，重启/升级不丢失。并支持**按对话放行**用户 / 频道 / 群组。

## 1. 设计原则

1. **环境变量最小化**：`.env` 只用于可选的运行参数；凭据完整时支持**一次性导入并跳过向导**（不完整则回退 `/setup`）。
2. **配置入库**：所有可调项存于数据库 `settings` + `secrets`（密钥加密），由设置界面读写。
3. **密钥加密落盘**：`bot_token`、`api_hash`、管理员密码哈希等用 Fernet 加密；密钥文件 `/data/encryption.key`。
4. **持久化**：数据库、媒体、密钥、设置均在 `/data` 卷内；`docker compose down/up` 不丢。
5. **安全默认**：未知用户/聊天默认**不归档**，需管理员放行（可切换模式）。

## 2. 首次运行引导（Setup Wizard）

### 2.1 启动模式

应用有两种模式：

| 模式 | 条件 | 行为 |
|---|---|---|
| `setup` | 数据库未标记 `onboarded` | 仅开放 `/setup`，其余路由重定向；不启动 bot |
| `running` | 已完成引导（`app_state.onboarded=true`） | 正常服务，启动 bot / worker |

### 2.2 一次性安装令牌（防远程劫持）

首次启动生成 `setup_token`，写入 **文件 `/data/SETUP_TOKEN`**，并在未引导阶段的启动日志输出一次。

访问 `/setup` 必须提交该令牌。完成后令牌删除，避免被他人抢先初始化。

### 2.3 向导步骤

1. **设置管理员**：用户名 + 密码（scrypt 哈希入库）。
2. **Telegram 凭据（单 Bot）**：Bot Token；`api_id` / `api_hash`（来自 my.telegram.org，仅用于自建 Local Bot API）。
   - 加密写入 `secrets`；**无需重启容器**（见 §4）。同一时间仅运行一个 Bot。
   - 可在设置中更换 Bot Token / API 凭据：变更会**热重启 bot-api**，历史归档保留，新消息由新 Bot 接收。
3. **绑定管理员 Telegram（可选，可稍后补）**：在 `/access` 访问控制页填写 Telegram 用户 ID（推荐）；绑定后给 bot 发 `/start` 可确认。
   - 该 ID 用于管理员入库放行、bot 管理命令与内联审批鉴权；与 Web 管理员账号是两套身份。
   - 注：bot 在引导完成后才启动；`/start` **不会**自动绑定，避免首个发消息者抢占管理员。
4. **访问模式**：`personal`（仅管理员）/ `allowlist`（白名单）/ `open`（全部允许，谨慎）。
5. 完成 → 写入 `app_state.onboarded=true`，进入 `running`。

> **仅 Bot 身份（单 Bot）**：不提供个人号/MTProto 登录，不保存用户会话；不做多账号 / 多 Bot 并发，仅在需要时更换凭据。

> 若部署者同时提供 `TGV_BOT_TOKEN`、`TGV_API_ID`、`TGV_API_HASH`、`TGV_WEB_PASSWORD`（可选用户名/访问模式/语言/管理员 ID），
> 首次启动会一次性导入并跳过向导；缺少任一项则回退 `/setup`。

## 3. 配置来源与优先级

```
首次引导:   环境变量(若完整) ──导入──► 数据库
运行期:     数据库 settings/secrets 为准（可通过设置界面热更新）
覆盖(调试): TGV_FORCE_ENV=1 时环境变量强制覆盖（默认关闭，计划）
```

- **不再要求**在 `.env` 中放 `BOT_TOKEN/API_ID/API_HASH/WEB_PASSWORD`；它们改由设置界面管理。
- `.env` 仅保留可选项：`TGV_DATA_DIR`、`TGV_TZ` 等非机密运行参数；数据库固定为 SQLite，无切库开关。

## 4. Local Bot API 生命周期（支持 UI 配置的关键）

`telegram-bot-api` 运行时需要 `api_id/api_hash`。为支持「设置界面填写 + 无需重启」：

- **由应用进程作为子进程管理** `telegram-bot-api`（读取数据库中的凭据）：
  - 引导完成/凭据变更 → 应用**热重启**该子进程（先停旧、再起新）。
  - 子进程退出自动看护重启为**计划**；应用本身由 supervisord 守护。
- supervisord 只负责 `uvicorn`（应用主进程）。环境变量完整时，数据库为空会自动导入并跳过向导。
- 健康检查包含「Local Bot API 可达」。

> 备选（实现简单版）：引导完成后提示用户 `docker compose restart`；但**目标方案**是热重启，零重启。

## 5. 应用设置界面（与当前 UI 对齐）

当前设置页 `/settings` 五个区块（全部持久化）：

| 区块 | 字段/能力 | 机密 |
|---|---|---|
| 常规 | 语言（zh/en，默认 zh）、时区（预设选择）、主题（system/dark/light）、每页条数、单文件上限（0=不额外限制，仍受 2000MB 限制） | 否 |
| Telegram | Bot Token、api_id、api_hash（Local Bot API）、代理 URL、连接测试、Web Push；更换凭据/代理会热重启 bot-api，历史保留 | 是（加密） |
| 媒体 | 单文件上限、thumb_max_px、sticker_format、下载/转码并发、磁盘配额、tmp 清理 | 否 |
| 存储备份 | 用量、立即/定时备份、保留数、设置导出/导入 | 部分 |
| 关于 | 版本、许可证、Python/SQLite、DB 路径 | 否 |

访问控制与任务为**独立页面**，不是设置页 Tab：

| 页面 | 能力 |
|---|---|
| `/access` | 访问模式、白名单规则、待审批列表、审计日志、`admin_tg_id` 绑定、入库速率上限 |
| `/jobs` | 队列状态、失败重试 |

已实现「媒体 / 存储备份 / 关于」设置 Tab、立即/定时备份、设置导出/导入、存储用量。

- 「连接测试」：检查 bot/api 配置、bot-api 进程、proxychains/代理，并实际调用 `getMe` 验证 Telegram 连通（经代理）。
- 变更即热生效（可热更新的项）；涉及子进程的重启由应用处理。

### 5.1 应用内代理（proxychains）

- 官方 `telegram-bot-api --proxy` **只影响 webhook**，不影响 TDLib 到 Telegram 的连接；因此应用用
  `proxychains4` 包裹 bot-api 子进程，使其 Telegram 出站走代理。
- 支持 `socks4://`、`socks5://`、`socks5h://`、`http://`、`https://`；可带用户名/密码；默认端口
  socks 1080、http 8080。
- 代理 URL 加密存 `secrets`；proxychains 配置写入 `/data/bot-api/proxychains.conf`（0600）。
- 保存/清除代理会热重启 bot-api；`proxy_dns` 开启，DNS 也经代理。
- 范围：**仅 bot-api 的 Telegram 出站**；应用与 `127.0.0.1` 的本地通信直连；Web Push 由应用直接访问浏览器推送服务，不经此代理。
- 运行镜像需安装 `proxychains4`（Dockerfile 已包含）；无该工具时会拒绝启用而不是静默直连。
- 该方式依赖 LD_PRELOAD 拦截 TCP，属于**实验性**；真实 Telegram 连接/性能需实机验证。更稳的替代是网络层
  VPN/透明代理或就近部署 bot-api。
- **导出/导入设置（已实现）**：仅导出非机密配置；含密钥的备份需用 `encryption.key` 解密（随备份保存）。
- **语言**：`language ∈ {zh, en}`，默认 `zh`；引导页与设置页均可切换。后端持久化为准，
  前端以 `localStorage` 记忆并即时生效，缺失时回退浏览器语言。

## 6. 访问控制与白名单

### 6.1 访问模式

| 模式 | 说明 |
|---|---|
| `personal` | 仅管理员本人可用（默认最安全） |
| `allowlist` | 仅白名单内的用户/频道/群组可归档 |
| `open` | 任何人/聊天都可归档（仅个人可信环境） |

### 6.2 数据表

```sql
CREATE TABLE access_rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,          -- user/chat/channel/group
    tg_id      INTEGER,
    username   TEXT,
    action     TEXT NOT NULL,          -- allow/deny
    scope      TEXT NOT NULL DEFAULT 'ingest', -- ingest/sync
    title      TEXT,
    note       TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (kind, tg_id, scope)
);

CREATE TABLE pending_requests (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    kind             TEXT NOT NULL,
    tg_id            INTEGER,
    username         TEXT,
    title            TEXT,
    sample_message_id INTEGER,
    first_seen       TEXT NOT NULL,
    last_seen        TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending', -- pending/approved/denied
    handled_by       INTEGER,
    handled_at       TEXT
);

CREATE TABLE audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor      TEXT,
    action     TEXT NOT NULL,
    target     TEXT,
    detail     TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
```

### 6.3 「按对话放行」流程

```
未知用户/频道/群组 发消息给 bot
   → 匹配不到 allow 规则
   → 写入/刷新 pending_requests（记录 kind/tg_id/username/title/最近样本）
   → 通知管理员：
        · 应用内待审批徽标（`/access` 访问控制页）
        · bot 给管理员发消息，内联按钮 [允许] [拒绝]
   → 管理员点击/命令
        · 允许 → 生成 access_rules(allow) → 仅对之后的新消息生效（Bot 无法回溯历史）
        · 拒绝 → access_rules(deny) 或仅标记 pending=denied
   → 记录 audit_log
```

### 6.4 管理员命令（bot）

| 命令 | 作用 |
|---|---|
| `/allow @user` / `/allow <chat_id>` / `/allow <t.me链接>` | 加入白名单 |
| `/deny @user` / `/deny <chat_id>` | 加入拒绝名单 |
| `/pending` | 查看待审批 |
| `/rules` | 查看规则 |
| `/mode personal\|allowlist\|open` | 切换访问模式 |

> 命令已接线：仅私聊、仅 `admin_tg_id` 可用；全部操作写审计日志。白名单对所有 **bot 接入来源** 生效。
> `/allow <t.me链接>` 仅解析用户名写入规则，不会发起抓取。未知来源首次出现时会给管理员发送
> 内联 `[允许][拒绝]` 按钮（回调同样校验管理员身份）。

### 6.5 UI

- `/access` 访问控制页：模式切换、规则表（新增/删除）、待审批卡片（允许/拒绝）、审计日志、管理员绑定、限流设置。
- **计划**：规则搜索/筛选/批量删除；消息详情页显示来源放行状态与一键加入白名单。

### 6.6 频道/群前提与防滥用

- **频道**：bot 必须被设为**管理员**，否则收不到 `channel_post`。
- **群**：默认隐私模式只收命令/提及/回复；需归档全部消息时关闭隐私模式或给 bot 管理员权限。
- **防滥用**：按发送者/聊天设置每分钟入库上限（默认 30/分，可配置）；超限丢弃并写审计。
- **限流**：已处理 Bot API `429 retry_after`（ingest 重试 + 任务退避）；全局约 30 msg/s、群内约 20 msg/min。
- 每发送者/聊天入库上限 `ingest_rate_per_min`（默认 30/分）已实现，超限丢弃并审计。
- 管理员绑定与入库放行、命令执行与内联审批均已实现，且只接受 `admin_tg_id`；
  `/allow <t.me链接>` 仅解析用户名，不发起抓取。
- 完整能力边界见 `docs/12`。

## 7. 持久化部署

- 唯一必需挂载：`./data:/data`（含 `db`、`media`、`encryption.key`、`SETUP_TOKEN`、`backups`）。
- `docker compose up -d` 后无需填写**任何机密环境变量**（使用示例默认值）即可进入 `setup` 向导完成配置。
- 升级/重建容器后配置仍在；备份包含数据库 + 媒体 + 密钥。
- 详见 `manual/configuration.md` 与 `manual/operations.md`。

## 8. 安全要点

- `setup_token` 会写入 `/data/SETUP_TOKEN` 并出现在引导期日志；不得暴露公网/公开日志，引导完成立即删除。
- 密钥（`encryption.key`）泄露等于凭据泄露；与备份分开安全保存。
- 所有密钥字段在 UI 显示为掩码；日志脱敏。
- 管理操作审计已实现；失败登录限速为**计划**；管理员建议强密码 + 可选 TOTP（P2）。
- 「open」模式有被滥用风险，默认不启用。

## 9. 验收标准

- 全新环境仅挂载 `/data`、使用默认 `.env`（不填机密），可通过 `/setup` 令牌完成初始化并正常归档。
- 修改 bot token / api 凭据后**无需重启容器**即生效（Local Bot API 热重启）；历史归档保留，新消息由新 Bot 接收。
- 未知聊天首次触发进入待审批；管理员一键允许后开始归档，并留审计记录。
- 重启/升级容器后所有设置、白名单、会话保持有效。
