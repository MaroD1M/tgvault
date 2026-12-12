# 09 · 路线图

## 里程碑总览

```
M0 脚手架/设计 ─► M1 Bot 转发归档 ─► M1.5 设置中心+访问控制 ─► M3 整理增强 ─► M4 进阶
 (本仓库)          Bot-only MVP        首启向导/白名单/持久化        搜索/标签/导出     分享/通知

注：原 M2（MTProto/链接/历史）因个人账号风险过高**已取消**，产品仅保留 Bot 身份。
勾选表示对应代码/工程已存在；**Docker 构建、真实 Telegram/Local Bot API 未在本环境验证**，
相应里程碑的「验收」仍需实机确认。
```

## M0 · 脚手架与设计（已完成）

- [x] 需求/架构/技术栈(已定稿 Vue+SQLite+DB 队列)/模块/数据库/媒体/UI/安全/设置与访问/参考项目
- [x] **Bot 能力边界与支持矩阵**（`docs/12`：可归档/忽略/非目标）
- [x] 单镜像 Dockerfile（多阶段：bot-api + 前端 + 运行）/ compose / supervisord / 配置示例
- [x] 后端可运行纵切：setup 引导 → 登录 → 设置 → 访问控制 → 审批/审计
- [x] 前端 Vue3+TS+Vite+Tailwind 脚手架（Setup/Login/Chat/Settings/Access/Jobs）并成功构建 dist
- [x] 加密设置服务、Local Bot API 子进程托管、访问策略与待审批
- [x] 中英双语 UI（`lib/i18n.ts`）+ 媒体防剧透遮罩骨架（`has_spoiler` → 模糊/点击显示）
- [x] 单元/纵切测试（crypto/auth/policy/normalize/link/queue/pipeline/commands/migrate/csrf/config/media/search/org/export/import/reminder/share/alembic/notify/thumbnails/custom-emoji/pagination/proxy/system/env-import/chats/pdf/botapi-log/share-password/revisions/delete/access-rules/saved-search/bulk/botapi-args）231 项通过
- [x] 轻量旧库升级：启动时自动补缺失列/索引（SQLite，幂等）
- [x] **Alembic 初始迁移 + 启动桥接**（空库 upgrade / 旧库 create_all+stamp / 已有版本 upgrade）
- [x] 本地验证脚本与实机 runbook：`scripts/verify-local.sh`、`docs/verification-runbook.md`
- [x] CI 基础：GitHub Actions（backend compile+pytest、frontend build）+ Makefile `check/verify`
- [x] CI lint（ruff）+ mypy + pip-audit + Python 锁文件（`requirements.lock`）

**验收**：`docker compose up` 后可 `/setup` 初始化并浏览 UI；`pytest` 通过。

## M1 · MVP：Bot 转发归档（单身份）

范围：R01, R04, R05, R06, R08, R09, R10, R12, R29, NFR01/02/03/04/07/09/14。

- [x] 应用托管 Local Bot API 子进程 + aiogram 接入（message/edited/channel_post + media_group 聚合）
- [x] 前端工程初始化（Vue 3 + Vite + Tailwind + Pinia；shadcn/Query 后续）
- [x] `normalize.from_aiogram` + `repository.upsert_message`（含各类媒体与 spoiler）
- [x] 媒体下载（Local `file_path` / 测试用 `local_path`）、内容寻址去重、缩略图、TGS→WebP
- [x] 聊天式 UI：媒体/来源徽标/防剧透/WS/增量加载/虚拟滚动、灯箱、主题、独立详情 `/message/{id}`、来源聊天 `/chat/{id}`、侧栏来源聊天入口
- [x] SQLite 初始化、健康检查、任务页（列表/统计/失败重试）
- [x] DB 队列（领取/租约回收/退避/`dedup_key`）与 worker
- [x] `media_group` 相册合并（0.8s 聚合 → 一条多媒体；caption/entities 取首条；编辑按 group 回退）
- [x] 编辑同步（`edited_*` → 更新 text/caption/entities/`edit_date`，不重复入库）
- [x] 回复/引用/主题与 `caption_entities` **入库**（字段已落库）
- [x] Bot API 429/`retry_after` 退避（ingest 重试 + 任务退避）
- [x] 实体渲染（RichText：underline/strikethrough/spoiler/blockquote/链接/mention；custom emoji 下载/渲染）
- [x] 文本 spoiler 点击/键盘揭示（与媒体遮罩一致）
- [x] 回复/引用/主题 UI（引用块、回复徽标、主题徽标；回复跳转与主题过滤已实现）
- [x] 每发送者/聊天入库上限（`ingest_rate_per_min`，默认 30/min）
- [x] 贴纸包 / GIF 批量导出（`db export --stickers [--gif]`）
- [ ] 大文件真机联调（至 2000MB）；需真实 Telegram/Local Bot API（非代码缺口）
- [x] worker 批内并发（BATCH_LIMIT）、下载/转码并发与心跳

**验收**：转发 150MB 视频 + 相册 + 三类贴纸，本地可浏览、可播放、显示来源；编辑后不重复入库。
（以上需真实 Telegram/Local Bot API 联调确认；本环境仅代码/测试验证。）

## M1.5 · 设置中心与访问控制（P0，关键体验）

范围：R21, R22, R23, R24, R25, R28, NFR11/13。

- [x] `/setup` 首启向导 + 一次性令牌；无需填写机密环境变量即可初始化
- [x] 环境变量一次性导入（完整凭据时跳过向导；不完整回退 /setup）
- [x] 设置中心 Tabs：常规 / Telegram / 媒体 / 存储备份 / 关于
- [x] `settings/secrets` 入库（Fernet 加密）+ 设置中心五 Tab（常规/Telegram/媒体/存储备份/关于）
- [x] Local Bot API **热重启**（改凭据不重启容器）；同一时间仅一个 Bot，可在设置中更换 Bot Token / API 凭据（历史归档保留）
- [x] 访问模式（personal/allowlist/open）+ `access_rules`
- [x] 未知来源 `pending_requests` + 站内审批 + **bot 内联审批按钮**
- [x] `admin_tg_id` 绑定（支持多个 ID，逗号分隔；`/start` 确认）与入库鉴权（管理员放行）
- [x] bot 管理命令 `/allow /deny /pending /rules /mode` 接线 + 审计（多管理员可用）
- [x] 设置/白名单持久化（代码完成；重启验证待实机）
- [x] 应用内代理（socks/http → proxychains4 包裹 bot-api；加密存储；实验性，需实机验证）

**验收**：全新环境仅挂载 `/data`、使用默认 `.env`（不填机密）完成初始化；未知聊天待审批→放行→归档；
改凭据无需重启容器；重启后设置与白名单保持。

## M2 · MTProto / 链接 / 历史（已取消）

**决策**：个人账号（MTProto/Telethon）存在封号与 ToS 风险，**移出范围**。产品仅保留 Bot 身份，
相关需求 R02/R03 作废；不保存任何用户会话。

- 保留：`ingest/link_parser.py` 仅供管理员命令识别 `@username` / `t.me` 用户名，**不发起网络抓取**。
- 媒体完整性（相册 `media_group`、文档/语音/音频）归入 M1/M3 继续补齐。
- `api_id/api_hash` 仅用于自建 **Local Bot API Server**，不代表用户账号。

**验收**：仓库内无个人账号登录/会话代码；所有归档来源均为转发给 bot 的消息。

## M3 · 整理增强（搜索/整理/导出/备份已完成）

范围：R11, R13, R16, NFR08。

- [x] 全文搜索：SQLite FTS5 trigram / LIKE 回退；分页 `offset/next_offset`、`type/chat_id` 过滤、前端高亮/加载更多
- [x] 标签 / 文件夹 / 收藏 / 备注 **后端 API**（`org_repo` + `/api/tags|folders|favorites|messages/{id}/*`）
- [x] 标签 / 文件夹 / 收藏 / 备注 **前端 UI**：消息详情模态 + `/library` 四 Tab；文件夹重命名/移动
- [x] 导出 JSON / HTML / **媒体打包**：`db export --package out.zip`（离线 HTML + 媒体 + manifest；缺失媒体计数）
- [x] **`db import`**：`--json` / `--package`（去重、媒体 blob/缩略图、事务/逐条容错）
- [x] 备份/恢复：SQLite `VACUUM INTO` + `.tar.gz`、安全解包、`media gc --orphans`
- [x] **编辑历史**：`message_revisions` 表 + 详情页展示；本地消息删除（含媒体/分享清理）
- [x] **保存搜索**、批量收藏/标签/文件夹/删除、选中导出 JSON/HTML
- [x] 缩略图：优先 Bot API `thumbnail.file_id`，失败回退 ffmpeg/Pillow（Alembic `0002`）
- [x] 媒体并发（下载/转码）、磁盘配额、临时文件清理；PDF 首页缩略图（pypdfium2）
- [x] 存储用量/关于 API、立即/定时备份、设置导出/导入
- [x] **PWA**：Manifest、安装、离线 App Shell；TanStack Query/Reka UI/dotLottie 落地

**验收**：中英文搜索准确；导出可在无服务时离线打开；备份可恢复 DB/媒体/密钥（SQLite）。

## M4 · 进阶（提醒/分享/回执已完成）

范围：R14, R17, R19, R20。

- [x] 提醒：`reminders` 表 + 30s 调度（bot 通知管理员）+ 详情/Library UI
- [x] 只读分享：令牌创建/撤销/过期、可选密码、访问统计、公开消息/文件夹读取、公开媒体 scope 校验、前端 `/s/{token}` 页
- [x] 新消息 **bot 回执**：`notify_admin_on_ingest`（默认关闭，访问控制页开关）
- [x] 媒体转 GIF / 贴纸包批量导出（`db export --stickers [--gif]`；工具缺失回退原文件）
- **非目标**：AI 摘要 / OCR / 语音转写（不实现、不调用外部识别/LLM 服务）；多账号 / 多 Bot 并发（单 Bot 可在设置中更换凭据）

**验收**：提醒可通知；分享链接不可写、过期/撤销后 404、媒体不越权；贴纸/GIF 导出可用。

## 优先级与放弃项

| 优先级 | 项 |
|---|---|
| P0 | R01,R04,R05,R06,R08,R09,R10,R21,R22,R23,R25 |
| P1 | R07,R11,R12,R13,R15,R24,R28,R29 |
| P2 | R14,R16,R30 |
| P3 | R17,R19,R20 |
| **不做/已取消** | R02,R03（个人账号）、保存自毁消息、ghost 模式、AI 训练数据 |

## 风险与依赖

- **实机验证缺口（最高优先）**：Docker 构建、真实 Telegram/Local Bot API、大文件均未在本环境验证。
- Local Bot API 构建较重 → Dockerfile 多阶段构建并缓存；bot-api 已固定提交 `5df614c91dab8662cfbb24a501ec89949fdcfebb`，可用 `BOT_API_REF` 覆盖。
- 前端构建链 → 镜像多阶段，固定 Node 版本与锁文件，避免运行时依赖。
- 中文分词 → SQLite FTS5 trigram 已实现；jieba 预分词 / Meilisearch 为计划。
- 配置入库 → 需严格加密密钥管理与备份（`encryption.key`）。
- 安全 → Web 写操作已启用双提交 CSRF；反向代理需正确传递 `https` 以设置 Secure Cookie。
