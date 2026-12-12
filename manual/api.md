# API 参考

> 状态说明：本文件只记录**当前已实现**的接口。未实现的设计端点统一列在
> [「计划接口」](#计划接口未实现) 一节，请勿按完成态使用。

- 基础路径：`/api`（媒体与 WebSocket 例外，见对应章节）
- 鉴权：登录后基于 `HttpOnly` + `SameSite=Lax` Cookie 会话（`tgv_session`）。
- **CSRF（已实现）**：登录/引导成功后服务端下发 Cookie `tgv_csrf`；所有写操作
  （`POST` / `PUT` / `PATCH` / `DELETE`）需携带请求头 `X-CSRF-Token: <token>`。
  `GET` / `HEAD` 免校验；`/api/login` 与 `/api/setup/*` 豁免。
- 响应：JSON；错误采用 FastAPI 默认格式 `{"detail": "..."}`（不是 `{"error": {...}}`）。
- 时间：ISO8601 UTC。
- 分页：当前仅支持 `limit`（消息默认 50，任务默认 100）；**没有** `cursor` / `next_cursor`。

## 1. 健康

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | 存活检查；返回 `{status, db, bot_api}` |

```json
{"status":"ok","db":true,"bot_api":true}
```

> 当前**没有** `worker` / `disk_free_mb` 等字段。

## 2. 引导与认证

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/setup/status` | 是否已完成引导 |
| POST | `/api/setup/verify` | 校验一次性令牌 `{"token":"..."}` |
| POST | `/api/setup/complete` | 提交管理员 + 凭据 + 访问模式，完成引导 |
| GET | `/setup` | 前端引导页（非 `/api`） |
| POST | `/api/login` | 登录 `{"username","password"}`，设置会话 Cookie |
| POST | `/api/logout` | 登出 |
| GET | `/api/me` | 当前登录状态 `{onboarded, username}` |

## 3. 设置与访问控制

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/settings` | 读取设置（机密掩码） |
| PUT | `/api/settings` | 更新明文设置（常规/媒体/备份等白名单键） |
| PUT | `/api/settings/secrets` | 更新机密（加密入库，触发 bot-api 热重启） |
| PUT | `/api/settings/proxy` | 设置代理 `{"url":"socks5://..."}`（加密、热重启；需 proxychains4） |
| DELETE | `/api/settings/proxy` | 清除代理并热重启 |
| POST | `/api/settings/test` | 连接测试（bot/api、bot-api、proxy/proxychains；实际 `getMe` 验证 Telegram） |
| GET | `/api/settings/export` | 导出非机密设置 |
| POST | `/api/settings/import` | 导入非机密设置 |

### 3.1 存储 / 备份 / 关于

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/storage` | 数据/媒体/备份占用、磁盘剩余、配额 |
| GET | `/api/about` | 版本、许可证、Python/SQLite、DB 路径 |
| GET | `/api/backups` | 备份归档列表 |
| POST | `/api/backup` | 立即创建备份（CSRF） |

### 3.2 访问控制

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/access/mode` / `PUT` | 访问模式 `personal/allowlist/open` |
| GET | `/api/access/rules` | 规则列表 |
| POST | `/api/access/rules` | 新增规则 `{"kind","tg_id","action","scope","username","title"}` |
| POST | `/api/access/rules/from-message/{id}` | 将该消息来源聊天加入允许名单 |
| DELETE | `/api/access/rules/{id}` | 删除规则 |
| GET | `/api/access/pending` | 待审批列表 |
| POST | `/api/access/pending/{id}/approve` | 允许（仅对之后的新消息生效；Bot 无法回溯历史） |
| POST | `/api/access/pending/{id}/deny` | 拒绝 |
| GET | `/api/access/audit?limit=` | 审计日志（默认 200） |

### 3.3 保存搜索

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/saved-searches` | 列表 |
| POST | `/api/saved-searches` | `{name,query,filters:{type?,chat_id?}}` |
| PATCH | `/api/saved-searches/{id}` | 更新名称/查询/过滤 |
| DELETE | `/api/saved-searches/{id}` | 删除 |

## 4. 消息（列表）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/messages?limit=&cursor=&chat_id=&type=&thread_id=` | 消息列表（按 id 倒序；返回 `items` 与 `next_cursor`） |
| GET | `/api/chats?limit=` | 来源聊天聚合（`tg_chat_id/title/message_count/last_date`） |

- 列表支持 `limit`、`chat_id`、`type`（`content_type`）、`thread_id`；返回 `{"items": [...]}`。
- 单条详情、收藏、标签、备注、文件夹与搜索见 4.1；本地删除见上方端点。

消息对象（实际字段）：

```json
{
  "id": 1024,
  "tg_chat_id": -1001234567890,
  "content_type": "photo",
  "text": null,
  "caption": "示例",
  "entities": [],
  "caption_entities": [],
  "media_group_id": null,
  "reply_to_message_id": null,
  "quote_text": null,
  "message_thread_id": null,
  "is_topic_message": false,
  "date": "2026-12-10T08:00:00+00:00",
  "sender_name": "Alice",
  "forward_kind": "channel",
  "forward_name": "Tech News",
  "message_link": "https://t.me/technews/88",
  "media": [
    {
      "id": 7,
      "kind": "photo",
      "status": "ready",
      "has_spoiler": true,
      "width": 1280,
      "height": 960,
      "duration": null,
      "mime": "image/jpeg",
      "has_thumb": true,
      "url": "/media/7",
      "thumb_url": "/media/7?thumb=1"
    }
  ]
}
```

### 4.1 搜索与整理

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/search?q=&limit=&offset=&type=&chat_id=` | 全文搜索 + 分页/类型/聊天过滤；返回 `next_offset` |
| GET | `/api/messages/{id}` | 消息详情 + `tags` / `is_favorite` / `note` |
| GET | `/api/messages/lookup?chat_id=&tg_id=` | 按 Telegram 消息定位本地 id（回复跳转） |
| GET | `/api/messages/{id}/revisions` | 编辑历史 |
| DELETE | `/api/messages/{id}` | 删除本地消息及无引用媒体/分享 |
| POST | `/api/messages/bulk/favorite` | `{ids,favorite}` 批量收藏/取消 |
| POST | `/api/messages/bulk/tags` | `{ids,tag}` 批量加标签 |
| POST | `/api/messages/bulk/folders` | `{ids,folder_id}` 批量加入文件夹 |
| POST | `/api/messages/bulk/delete` | `{ids}` 批量本地删除 |
| POST | `/api/messages/bulk/export` | `{ids,format:json|html}` 下载选中导出 |
| POST | `/api/messages/{id}/tags` | 覆盖式设置标签 `{"tags":["科技","idea"]}` |
| POST | `/api/messages/{id}/favorite` | 切换收藏，返回 `{message_id,is_favorite}` |
| GET | `/api/favorites` | 收藏消息列表 |
| PUT | `/api/messages/{id}/note` | 设置备注 `{"body":"..."}`；空 body 删除备注 |
| GET | `/api/tags` / `POST` | 标签列表 / 创建 `{"name","color?"}` |
| GET | `/api/tags/{id}/messages?limit=` | 某标签下的消息 |
| GET | `/api/folders` / `POST` | 文件夹列表 / 创建 `{"name","parent_id?"}` |
| POST | `/api/folders/{id}/messages` | 加入文件夹 `{"message_ids":[1,2]}` |
| PATCH | `/api/folders/{id}` | 重命名/移动 `{"name","parent_id"}`（防环） |
| GET | `/api/folders/{id}/messages?limit=` | 某文件夹下的消息 |
| DELETE | `/api/folders/{id}` | 删除文件夹（子文件夹 parent 置空） |

> 前端已提供 `/library`（收藏/标签/文件夹/提醒）与消息详情模态；搜索页与列表均可打开详情。
> 列表 `items` 为普通 message 字段；`tags/is_favorite/note` 仅由 `GET /api/messages/{id}` 返回。

### 4.2 提醒与分享

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/messages/{id}/reminder` | 设置提醒 `{"remind_at":"ISO8601"}` |
| GET | `/api/reminders?status=pending|sent|all&limit=` | 提醒列表（含消息摘要） |
| DELETE | `/api/reminders/{id}` | 删除提醒 |
| POST | `/api/share` | 创建分享 `{"scope_type":"message|folder","scope_id":1,"expires_in":3600}` |
| GET | `/api/share` | 分享列表 |
| DELETE | `/api/share/{token}` | 撤销分享 |
| GET | `/api/public/share/{token}` | **公开只读**：scope + messages（无效/过期/撤销→404） |
| GET | `/api/public/share/{token}/media/{media_id}?thumb=` | **公开只读**媒体；校验 token 与 scope |

> 提醒到期由 runtime 每 30s 检查，通过 bot 通知 `admin_tg_id`；无管理员/ bot 时保持 pending。
> `/s/{token}` 公开只读前端页已实现；分享创建/撤销在消息详情与文件夹 Library 中。
> `notify_admin_on_ingest` 默认 false；开启后新归档消息会 bot 私聊通知 `admin_tg_id`。

## 5. 媒体

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/media/{id}` | 原始媒体（鉴权；inline） |
| GET | `/media/{id}?thumb=1` | 缩略图（存在时返回，否则回退原件） |
| GET | `/api/custom-emoji/{id}` | 自定义表情渲染图（鉴权；WebP/原件，长缓存） |

> 当前没有 `?format=gif` 等贴纸产物参数。

## 6. 任务队列

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/jobs?status=&limit=` | 任务列表 + 状态统计 `{items, stats}` |
| POST | `/api/jobs/{id}/retry` | 重试失败任务 |

## 7. 实时

| 方法 | 路径 | 说明 |
|---|---|---|
| WS | `/ws` | 登录后连接；推送 `{"type":"message","item":{...}}` |

## 8. 归档入口（仅 Bot）

> 归档来源仅为用户**转发/直发**给 bot 的消息，由 bot 进程自动入库；**没有** `t.me` 链接或历史抓取 API。
> `api_id/api_hash` 仅用于自建 Local Bot API Server，不代表用户账号。

## 9. 错误格式与状态码

FastAPI 默认返回：

```json
{"detail": "未登录或会话已过期"}
```

| HTTP | 场景 |
|---|---|
| 400 | 参数/校验失败（如用户名过短、密码过短、访问模式非法） |
| 401 | 未登录 / 会话过期 / 用户名或密码错误 |
| 403 | 尚未完成引导 / 安装令牌无效 / CSRF 校验失败 |
| 404 | 资源不存在（消息、媒体、任务、规则、待审批项） |
| 409 | 未完成引导时尝试登录 |
| 500 | bot-api 重启失败等内部错误 |

## 10. 计划接口（未实现）

以下端点**当前不存在**，仅作为后续设计目标，请勿在调用方依赖：

- `/api/export`、`/api/export/{job_id}/download`（当前仅 CLI 导出）
- `/api/sync/state`

## 11. 脚本示例

```bash
# 登录后获取 cookie（示例）
curl -c cj -b cj -X POST http://127.0.0.1:8080/api/login \
  -d 'username=admin&password=***'

# 读取消息与任务（GET 免 CSRF）
curl -b cj http://127.0.0.1:8080/api/messages
curl -b cj http://127.0.0.1:8080/api/jobs
```

> 写操作示例需先从 `tgv_csrf` Cookie 读取 token，并加请求头
> `X-CSRF-Token: <token>`。
