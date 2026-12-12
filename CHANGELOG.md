# Changelog

## 0.2.2 (2026-12-12)

### Fixed

- 修正 Local Bot API 启动参数：使用镜像实际支持的 `--http-ip-address` 替代 `--http-address`，解决 bot-api 立即退出、无法接收 Telegram 消息的问题。
- 增加启动参数回归测试；旧日志中的 `unrecognized`/`usage` 错误会归类为参数/镜像不兼容，而不是网络问题。

### Tests

- 231 项测试通过；ruff/mypy/pip-audit/前端构建通过。

## 0.2.1 (2026-12-12)

### Features

- 消息上下文：回复跳转、按论坛主题过滤；消息详情本地删除（清理无引用媒体/分享链接）。
- 编辑历史：`message_revisions` + `GET /api/messages/{id}/revisions` + 详情展示。
- 访问控制：规则搜索/动作/范围筛选、全选批量删除、来源聊天一键加白、多管理员 ID。
- 安全：登录失败限流（IP + 用户名，5 次/分钟）。
- 分享：可选访问密码、访问次数/最近访问时间；密码媒体使用短期 Cookie。
- 媒体：`telegram_file_unique_id` 复用、`ffmpeg_threads`、贴纸 `?format=gif`。
- 运维：bot-api 退避自动重启、worker 心跳、健康检查磁盘信息、`tgvault db check`。
- 搜索/批量：保存搜索、批量收藏/标签/文件夹/删除、选中导出 JSON/HTML。
- 前端：TanStack Query、Reka UI Dialog、dotLottie 加载动画、PWA Manifest/离线 Shell。

### Tests

- 230 项测试通过；ruff/mypy/pip-audit/前端构建通过。

### Removed

- 移除 Web Push（VAPID、订阅/API/UI/Service Worker、`pywebpush`/`py-vapid` 依赖）；新增迁移 `0007` 删除遗留订阅表。

### Fixed

- bot-api 启动失败时保留 stderr 到 `/data/logs/bot-api.log`，设置页「连接测试」显示退出原因与日志路径。
- 应用日志改为 Docker 标准输出/错误（`docker logs` / 群晖 Container Manager 可见）。
- 保存/读取 Telegram 凭据时去除首尾空白；启动前校验 `api_id` 与 `api_hash` 格式。
- 启动时显式创建 `/data/bot-api/tmp`。

## 0.2.0 (2026-12-11)

在 0.1.0 基线上补齐通知、导入、运维与体验能力。

### Features

- 数据导入：`db import --json/--package`，支持消息/媒体/缩略图与逐条容错。
- 设置与备份：设置导出/导入、存储/关于、立即/定时备份与保留数清理。
- 媒体：下载/转码并发、磁盘配额、临时文件 TTL、PDF 首页缩略图。
- 体验：五 Tab 设置、`/chat/{id}`、虚拟滚动、侧栏来源聊天、环境变量引导导入。
- 工程：需求锁文件、CI ruff/mypy/pip-audit、Alembic 0004。

### Changed

- 单文件上限 0 仅表示应用层不额外限制（仍受 Local Bot API 2000MB 约束）。
- 代理保存后校验 bot-api 启动结果；失败返回 502，不再静默成功。
- SETUP_TOKEN 同时写入启动日志与 `/data/SETUP_TOKEN`，初始化后删除。

### Tests

- 230 项测试通过；ruff/mypy/pip-audit/前端构建通过。

## 0.1.0 (2026-12-11)

首个可发布基线：纯 Bot、SQLite only、单 Bot（可更换凭据）。

### Features

- Bot 接入：转发/直发、频道/群、编辑同步、相册合并、回复/引用/主题。
- 媒体：图片/视频/动画/语音/音频/文档/PDF 首页缩略图/贴纸（TGS→WebP/GIF）、custom emoji、防剧透、Telegram 缩略图优先；并发/磁盘配额/临时清理。
- 归档：SHA256 去重、DB 任务队列/重试、WebSocket 实时、入库限流、429 退避。
- 访问控制：personal/allowlist/open、按 id/username 规则、待审批（Web + bot 内联）、管理员绑定、命令与审计。
- 整理：全文搜索（FTS5/LIKE、分页/过滤/高亮）、标签/文件夹/收藏/备注、提醒、文件夹重命名/移动/删除。
- 分享：可过期/撤销令牌、公开只读页与媒体 scope 校验；bot 回执。
- 前端：中英双语、灯箱、system/dark/light 主题、`/message/{id}`、`/chat/{id}`、虚拟滚动、侧栏来源聊天、五 Tab 设置。
- 数据：SQLite 备份/恢复（手动/定时）、JSON/HTML/媒体 ZIP 导入导出、贴纸/GIF 导出、孤儿媒体清理。
- 设置：首启向导/环境导入、加密凭据、配置热重启、代理（proxychains，实验性）、设置导出导入。
- 工程：Alembic 0001–0004、启动迁移桥接、ruff/mypy/pip-audit/锁文件 CI、镜像构建、本地验证脚本。

### Non-goals

- 个人账号/MTProto、任意 t.me 链接/历史、多账号/多 Bot 并发、PostgreSQL。
- Secret Chat/自毁消息、原生 Story、Business/付费媒体、Telegram 侧删除追踪。
- AI 摘要/OCR/语音转写。
