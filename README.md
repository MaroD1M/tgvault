# TGVault — Telegram 本地聊天式归档（单镜像自托管）

TGVault 是一个**开源自托管**的 Telegram 归档服务：把**转发给 bot** 的文字、图片、视频、语音、文档、
**贴纸/表情**抓取到**本地磁盘**，并在浏览器中以**聊天记录（备忘录）**的形式展示，保留**来源 / 转发人**等元数据。

> 一句话：*你把内容转发给 bot，TGVault 在本地为你重建一份可浏览的「聊天记录」。*

---

## 核心特性（已实现）

- **纯 Bot 身份（单 Bot）**：只使用 Bot API（含 Local Bot API 大文件），**不需要、也不使用个人账号会话**，规避账号封禁风险；
  同一时间仅运行一个 Bot，可在设置中更换 Bot Token / API 凭据。
- **全媒体落地**：文字、图片、视频、动画、语音、文档、**贴纸（TGS / WebM / WebP）与自定义 emoji**。
- **聊天式浏览**：Vue 3 SPA，实时追加、来源徽标；相册合并为一条多媒体消息；
  富文本实体/文本防剧透、回复引用、论坛主题徽标。
- **中英双语界面**：切换 中文 / English，语言偏好持久化。
- **全文搜索**：SQLite FTS5 trigram（中文子串友好）；不支持时回退 LIKE；前端 `/search`。
- **整理**：消息详情模态（收藏/标签/备注/加入文件夹/提醒）+ `/library` 浏览收藏、标签、文件夹、提醒。
- **提醒**：到期由 bot 通知管理员。
- **只读分享**：消息/文件夹创建可过期/可撤销、可选密码链接，访问统计；公开 `/s/{token}` 页与媒体 scope 校验。
- **通知**：可选 bot 私聊回执。
- **实时与任务**：WebSocket 实时追加新消息；DB 任务队列与任务页，失败可重试；编辑历史、主题过滤、回复跳转、本地删除。
- **媒体防剧透**：原消息的 spoiler 图片/视频默认模糊遮罩，点击（或键盘）显示。
- **来源追踪**：记录原始聊天、发送者、转发来源（用户 / 隐藏用户 / 群 / 频道）与直达链接。
- **访问白名单**：按对话/用户名放行，未知来源进入待审批；Web 审批 + bot 内联 `[允许][拒绝]`，
  支持搜索/批量规则、多管理员、`/allow /deny /pending /rules /mode` 与每来源入库限流。
- **应用内设置**：首次运行向导 + 设置中心（常规 / Telegram / 媒体 / 存储备份 / 关于），凭据加密入库，改配置无需重启容器；
  更换 Bot Token / API 凭据会热重启 bot-api（历史归档保留，新消息由新 Bot 接收）；访问控制与任务为独立页面。
- **应用内代理（实验性）**：设置 socks/http 代理后，bot-api 的 Telegram 出站经 `proxychains4`；本地 127.0.0.1 直连。
- **单镜像部署**：`docker compose up -d` 仅启动**一个**容器（内含 Local Bot API Server + 应用 + 前端）。
- **数据自主 + 持久化**：仅 SQLite（WAL）+ 本地媒体目录；配置/白名单/媒体随 `/data` 持久化，
  旧库启动时幂等补齐新增列/索引；支持 JSON/HTML/媒体 ZIP 导入导出、贴纸/GIF 导出、SQLite 备份/恢复、孤儿媒体清理。
- **检索与批量**：全文搜索、类型/来源聊天过滤、保存搜索、批量收藏/标签/文件夹/删除/导出。
- **前端体验**：媒体灯箱、system/dark/light 主题、`/message/{id}`、`/chat/{id}`、虚拟滚动、PWA 安装/离线 Shell、移动端导航。

## 计划特性

- Webhook 模式（需公网 HTTPS）；外部搜索/存储后端（可选架构扩展）。
- **非目标**：AI 摘要 / OCR / 语音转写；多账号 / 多 Bot 并发。
  详见 [`docs/09-roadmap.md`](docs/09-roadmap.md)。

## 预览

| 消息流 | 全文搜索 / 保存搜索 |
|---|---|
| ![消息流](docs/screenshots/chat.png) | ![搜索](docs/screenshots/search.png) |
| **批量操作** | **设置中心** |
| ![批量操作](docs/screenshots/bulk.png) | ![设置](docs/screenshots/settings.png) |

移动端：

| 聊天 | 导航抽屉 |
|---|---|
| <img src="docs/screenshots/mobile-chat.png" width="300" alt="移动端聊天"> | <img src="docs/screenshots/mobile-nav.png" width="300" alt="移动端导航"> |

> 截图使用本地演示数据生成；实际界面随主题、语言和数据变化。

## 一键部署（Docker Compose，无需填写机密）

```bash
cp .env.example .env                                # 仅非机密运行参数，可保持默认
docker compose up -d
cat ./data/SETUP_TOKEN                             # 或 docker logs tgvault | grep setup_token
# 打开 http://127.0.0.1:8080/setup ，输入令牌，在界面完成配置
```

所有配置（bot 凭据、api 凭据、管理员、白名单）都在**应用设置界面**完成并持久化，无需编辑 `.env` 中的机密。
完整步骤见 [`manual/quickstart.md`](manual/quickstart.md)。

## 发布 / 镜像

- **本地构建/导出到群晖**：`docker buildx build ...` → `docker save` → 群晖 `docker load`。
- **GitHub Actions**：推送 `v*` 标签后自动构建并推送 GHCR 镜像。
- **群晖部署**：使用 `docker-compose.nas.yml`（不含 build）。
- 完整发布检查、tag、回滚与导入步骤见 [`docs/PUBLISHING.md`](docs/PUBLISHING.md)。

## 目录

```
tgvault/
├── README.md / CHANGELOG.md / SECURITY.md
├── docs/                     # 详细设计、能力矩阵、发布说明（PUBLISHING.md）
├── manual/                   # 部署与使用手册
├── deploy/                   # 进程管理 / 反向代理配置
├── config/                   # 示例配置
├── src/tgvault/              # 后端源码
├── frontend/                 # Vue 3 SPA 源码
├── alembic/                  # 数据库迁移
├── tests/                    # pytest
├── scripts/                  # 本地验证脚本
├── .github/workflows/        # CI + GHCR 镜像构建
├── Dockerfile                # 单镜像构建（含 Local Bot API Server）
├── docker-compose.yml        # 源码构建部署
├── docker-compose.nas.yml    # 预构建镜像 / 群晖部署（不含 build）
└── pyproject.toml
```

## 定位与边界

- **能做**：把你**有权访问**的聊天内容归档到本地；突破 bot 的文件大小限制（自建 Local Bot API Server）。
- **不能做 / 不做**：抓取你账号无权访问的私密内容；保存**阅后即焚 / 自毁消息**（违反 Telegram API 条款 1.4）；
  把数据用于训练 AI（违反 Telegram API 条款 1.5）。详见 [`docs/08-security-legal.md`](docs/08-security-legal.md)。
- **能力边界**：纯 Bot；哪些消息可归档、哪些忽略、哪些非目标，见
  [`docs/12-bot-capability-matrix.md`](docs/12-bot-capability-matrix.md)。

## 文档

- 设计文档索引：[`docs/README.md`](docs/README.md)
- Bot 能力矩阵：[`docs/12-bot-capability-matrix.md`](docs/12-bot-capability-matrix.md)
- 使用手册索引：[`manual/README.md`](manual/README.md)
- 发布与镜像：[`docs/PUBLISHING.md`](docs/PUBLISHING.md) · 安全政策：[`SECURITY.md`](SECURITY.md) · 变更：[`CHANGELOG.md`](CHANGELOG.md)

## 许可证

本项目**自有代码采用 MIT**（见 `LICENSE`）。注意：参考的部分上游项目（`GeiserX/Telegram-Archive`、
`Ajaxy/telegram-tt`、`morethanwords/tweb` 等）为 **GPLv3**，本项目**仅借鉴其设计思想、不复制其代码**。
详见 [`docs/10-references.md`](docs/10-references.md)。

## 免责声明

请仅归档你有权保存的内容，遵守当地法律与 Telegram 服务条款。因滥用导致的账号限制或法律风险由使用者自负。
