# Changelog

## 0.2.0 (2026-12-11)

在 0.1.0 基线上补齐通知、导入、运维与体验能力。

### Features

- Web Push：VAPID、订阅/退订、测试通知、新消息推送（HTTPS/localhost）。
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
- 分享：可过期/撤销令牌、公开只读页与媒体 scope 校验；bot 回执与 Web Push 通知。
- 前端：中英双语、灯箱、system/dark/light 主题、`/message/{id}`、`/chat/{id}`、虚拟滚动、侧栏来源聊天、五 Tab 设置。
- 数据：SQLite 备份/恢复（手动/定时）、JSON/HTML/媒体 ZIP 导入导出、贴纸/GIF 导出、孤儿媒体清理。
- 设置：首启向导/环境导入、加密凭据、配置热重启、代理（proxychains，实验性）、设置导出导入。
- 工程：Alembic 0001–0004、启动迁移桥接、ruff/mypy/pip-audit/锁文件 CI、镜像构建、本地验证脚本。

### Non-goals

- 个人账号/MTProto、任意 t.me 链接/历史、多账号/多 Bot 并发、PostgreSQL。
- Secret Chat/自毁消息、原生 Story、Business/付费媒体、Telegram 侧删除追踪。
- AI 摘要/OCR/语音转写。
