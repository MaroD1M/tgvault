# Changelog

## 0.1.0 (unreleased)

首个可发布基线：纯 Bot、SQLite only、单 Bot（可更换凭据）。

### Features

- Bot 接入：转发/直发、频道/群、编辑同步、相册合并、回复/引用/主题。
- 媒体：图片/视频/动画/语音/音频/文档/贴纸（TGS→WebP/GIF）、custom emoji、防剧透、Telegram 缩略图优先。
- 归档：SHA256 去重、DB 任务队列/重试、WebSocket 实时、入库限流、429 退避。
- 访问控制：personal/allowlist/open、按 id/username 规则、待审批（Web + bot 内联）、管理员绑定、命令与审计。
- 整理：全文搜索（FTS5/LIKE、分页/过滤/高亮）、标签/文件夹/收藏/备注、提醒、文件夹重命名/移动/删除。
- 分享：可过期/撤销令牌、公开只读页与媒体 scope 校验；新消息 bot 回执。
- 前端：中英双语、灯箱、system/dark/light 主题、`/message/{id}`、cursor 增量加载。
- 数据：SQLite 备份/恢复、JSON/HTML/媒体 ZIP、贴纸/GIF 导出、孤儿媒体清理。
- 设置：首启向导、加密凭据、配置热重启、应用内代理（proxychains，实验性）。
- 工程：Alembic 0001–0003、启动迁移桥接、GitHub Actions CI/镜像构建、本地验证脚本。

### Non-goals

- 个人账号/MTProto、任意 t.me 链接/历史、多账号/多 Bot 并发、PostgreSQL。
- Secret Chat/自毁消息、原生 Story、Business/付费媒体、Telegram 侧删除追踪。
- AI 摘要/OCR/语音转写。
