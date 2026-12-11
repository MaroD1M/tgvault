# 07 · 聊天式 UI 设计

## 1. 目标

在浏览器中还原「像 Telegram 一样的聊天浏览体验」，但数据全部来自本地归档。
已提供来源徽标；**搜索、消息详情/整理、收藏/标签/文件夹、提醒、只读分享页已实现**。

## 2. 信息架构

```
┌──────────────┬─────────────────────────────────────────────┐
│ 侧边栏        │  聊天区 / 消息流                              │
│              │                                             │
│ 搜索框        │  ┌─ 日期分隔 ────────────────────────────┐   │
│ 文件夹        │  │                                      │   │
│  ├ 收件箱     │  │  [来源徽标] 发送者/转发人              │   │
│  ├ 收藏       │  │  ┌───────────────┐                    │   │
│  ├ 自定义...  │  │  │  文本/媒体气泡  │  时间               │   │
│ 标签          │  │  └───────────────┘                    │   │
│ 来源聊天       │  │                                      │   │
│ 任务状态       │  └──────────────────────────────────────┘   │
│ 设置          │        （虚拟滚动加载更多 / 实时追加）        │
└──────────────┴─────────────────────────────────────────────┘
```

> 技术形态（现状）：**Vue 3 + TypeScript + Vite SPA**，Tailwind + Pinia（已接入，暂无 store）+ WebSocket 实时更新。
> **计划**：shadcn-vue、TanStack Query、虚拟列表、dotLottie。构建产物随镜像发布，由 FastAPI 静态托管（运行时无 Node）。
>
> 当前侧边栏为消息、搜索、整理（`/library`）、访问控制、任务、设置与语言切换。

## 3. 页面清单

### 3.1 已实现路由

| 路由 | 页面 | 说明 |
|---|---|---|
| `/` | 消息流（收件箱） | 全部归档；cursor 增量加载（IntersectionObserver + 加载更多） |
| `/jobs` | 任务状态 | 下载/转码队列与失败重试 |
| `/setup` | 首启引导 | 一次性令牌保护；管理员、Bot 凭据、访问模式 |
| `/login` | 登录 | 用户名 + 密码 |
| `/settings` | 设置 | 常规 + Telegram 两个区块 |
| `/access` | 访问控制 | 访问模式、白名单规则、待审批、审计日志、`admin_tg_id`、限流 |
| `/search` | 搜索 | 防抖 + 类型过滤 + 加载更多；关键词高亮 |
| `/library` | 整理 | Tabs：收藏 / 标签 / 文件夹 / 提醒 / 分享管理；文件夹重命名/移动/删除 |
| `/s/{token}` | 分享视图 | 公开只读；展示分享消息/文件夹与公开媒体；无效/过期空态 |
| `/message/{id}` | 独立消息详情 | 直接打开可用；Chat/Search/Library 仍用模态 |
| 模态 | 消息详情/整理 | 任意消息打开：元数据、媒体、收藏、标签、备注、提醒、加入文件夹、分享 |

### 3.2 计划路由（未实现）

| 路由 | 页面 | 说明 |
|---|---|---|
| `/chat/{chat_id}` | 单个来源聊天 | 按来源聊天过滤 |
| `/settings/access` | 访问控制（旧路径） | 现为独立 `/access` |

## 4. 数据模型 → 视图映射

```python
@dataclass
class MessageView:
    id: int
    bubble_kind: str          # text/media/sticker/system
    text_html: str            # 实体渲染后的安全 HTML
    caption_html: str | None
    date_local: str
    sender: str | None
    forward_badge: ForwardBadge | None   # {kind, name}（链接展示为计划）
    source_chat: str | None   # 计划
    media: list[MediaView]    # {id, kind, thumb, sticker_format, w,h,duration}
    tags: list[str]           # 计划
    is_favorite: bool         # 计划
    note: str | None          # 计划
    status: str               # ready/downloading/failed
```

> 已实现字段：id、气泡类型、text/caption、日期、发送者、转发徽标、媒体、状态。
> `source_chat` / `tags` / `is_favorite` / `note` 为**计划**，当前 API 不返回。

- 文本实体（`entities` 与 `caption_entities`）经 `RichText` 白名单渲染，**禁止原始 HTML 注入**。
  支持：bold / italic / underline / strikethrough / spoiler / code / pre / blockquote / expandable_blockquote /
  text_link / text_mention / custom_emoji（本地图片）/ mention / hashtag / url 等；未知类型降级为纯文本（详见 `docs/12`）。
- 文本 `spoiler` 与媒体 spoiler 一致：默认遮罩，点击/键盘揭示；`RichText` 内实现。
- `forward_badge` 当前展示“转发自 X / 来自频道 Y”；“原消息 ↗”链接展示为**计划**。
- 媒体按网格（相册 `media_group` 合并为**一条**多媒体消息）或单块渲染；贴纸按 `sticker_format` 选择 `<img>/<video>`。
- **回复/引用**：气泡上方显示“回复 #id”徽标与引用块 `quote`（详情跳转待补）；**论坛主题**显示主题徽标（按主题过滤待补）。
- **反应/服务消息**：当前不渲染 reactions（忽略）；pinned/成员变动等服务消息不进入消息流。

## 5. 交互与技术

| 交互 | 技术 |
|---|---|
| 组件/样式 | Vue 3 SFC + Tailwind（shadcn-vue/Reka UI 为**计划**） |
| 状态/缓存 | Pinia 已接入（暂无 store）；TanStack Query 为**计划** |
| 消息加载 | 已实现 cursor 增量加载；真正虚拟滚动（vue-virtual-scroller / TanStack Virtual）仍为**计划** |
| 实时追加 | WebSocket（`/ws`）→ 增量插入（已实现） |
| 搜索 | 已实现：300ms 防抖、类型过滤、加载更多、关键词高亮（实体格式不保留） |
| 标签/收藏/备注 | 已实现：详情模态内编辑，保存后刷新来源列表；乐观更新/回滚为计划 |
| 媒体灯箱 | 已实现：Teleport `<dialog>`，Esc/遮罩关闭，焦点管理 |
| 贴纸动画 | `<img>` / `<video>`（已实现）；dotLottie 为**计划** |
| 主题 | 已实现 system/dark/light（CSS 变量 + `prefers-color-scheme`）；浅色为覆盖式适配 |
| 移动端 | 响应式单栏 + 抽屉（基础响应式已实现） |
| 防剧透媒体 | `has_spoiler` → 模糊遮罩 + 点击/键盘显现（`SpoilerMedia`，已实现） |
| 文本实体 | 实体白名单渲染；`spoiler` 文本同样可揭示（已实现） |
| 相册/引用/主题 | `media_group` 合并、回复/引用块、主题标识（已实现；跳转/过滤待补） |
| 国际化 | `lib/i18n.ts`（zh/en 词表）+ 侧栏语言切换 + 设置持久化（已实现） |

> 构建：Docker 前端阶段 `node:22-alpine` → `vite build` → `dist` 复制进运行镜像；
> FastAPI `StaticFiles` + SPA fallback 托管。类型由 `openapi-typescript` 从后端 OpenAPI 生成。

## 5.1 设置中心与访问控制 UI

- **首次引导 `/setup`**：分步表单（管理员 → Bot Token 与 Local Bot API 凭据 → 访问模式），提交时需一次性令牌；
  完成后自动进入应用。
- **设置中心 `/settings`**：当前仅「常规 / Telegram」两个区块；
  「媒体 / 存储备份 / 关于」等 Tab 为**计划**。凭据字段掩码显示；提供「连接测试」。
- **访问控制 `/access`**（独立页面，非设置 Tab）：
  - 顶部切换访问模式（personal / allowlist / open）。
  - 「待审批」卡片列表：显示来源类型/名称/ID/最近时间/样本，按钮「允许 / 拒绝」。
  - 「规则」表：新增/删除；搜索、按类型筛选、批量删除为**计划**。
  - 「管理员 Telegram」与「入库限流」小卡片：绑定 `admin_tg_id`、设置 `ingest_rate_per_min`。
  - 「审计日志」：时间线，记录放行/拒绝/设置变更。
- **任务 `/jobs`**：独立页面，队列状态与失败重试。
- 消息详情页「加入白名单」快捷操作为**计划**。
- **仅 Bot 身份**：不提供个人号/MTProto 登录；`api_id/api_hash` 仅用于自建 Local Bot API Server。
- **管理员身份**：在「访问控制」页填写 `admin_tg_id`（绑定后给 bot 发 `/start` 确认）；
  用于管理员入库放行、bot 命令与内联审批；与 Web 登录账号不同。
- 其它取舍（reactions/poll/location 忽略，story/business/paid 非目标）见 `docs/12`。

## 5.2 国际化（中英双语）

- 文案集中在 `frontend/src/lib/i18n.ts` 的 `zh`/`en` 词表中，通过 `t(key, params)` 取用，禁止在模板硬编码中文。
- 首选语言优先级：`localStorage` → 后端 `settings.language` → 浏览器 `navigator.language` → 默认 `zh`。
- 侧栏提供「中文 / EN」切换，设置页「语言」下拉与后端持久化同步；切换即时生效并写入 `<html lang>`。
- 日期/数字使用 `toLocaleString()` 随语言本地化；后端消息（错误提示）保留原文，前端兜底为本地化文案。

## 5.3 防剧透媒体

- `SpoilerMedia` 组件根据 `has_spoiler` 决定是否遮罩：默认 `blur(22px)` + 居中「点击显示」胶囊。
- 交互：点击、`Enter`、`Space` 解除；遮罩态 `role="button"` 且可 Tab 聚焦，满足键盘可达。
- 动效尊重 `prefers-reduced-motion`；遮罩仅为展示效果，媒体访问仍需鉴权。

## 6. 视觉规范

- 气泡圆角 12px，最大宽度 680px；当前为单侧气泡，左右区分/按来源着色为**计划**。
- 时间显示：当前气泡内显示本地日期时间；按日分组、气泡边角 HH:mm、详情页时区为**计划**。
- 来源徽标：小号胶囊 + 图标，颜色区分 user/chat/channel。
- 媒体：图片圆角、视频显示时长与播放键、贴纸无背景直接浮于气泡。
- 防剧透媒体：默认模糊 + 半透明遮罩 + 居中提示胶囊，点击后还原清晰。
- 空状态明确；媒体失败显示不可用占位。单条“点击重试”为**计划**。

## 7. 可访问性

- 目前仅防剧透媒体保证键盘可达（Tab/Enter/Space）。列表与弹窗的完整键盘导航为**计划**。
- 对比度符合 WCAG AA；贴纸/媒体提供 `alt` 或说明。
- 动画尊重 `prefers-reduced-motion`（关闭自动播放贴纸/视频）。

## 8. 鉴权与分享

- 全站默认需登录（用户名+密码，会话 Cookie）。
- **CSRF（已实现）**：服务端下发 Cookie `tgv_csrf`，写操作需带请求头 `X-CSRF-Token`；
  `GET/HEAD` 免校验，`/api/login` 与 `/api/setup/*` 豁免。
- **分享（已实现）**：令牌创建/撤销/过期、公开消息/文件夹读取、公开媒体 scope 校验；
  前端 `/s/{token}` 公开只读页与消息/文件夹分享入口已接入。

## 9. 性能

- 列表按 `limit` 拉取（消息默认 50），当前一次加载最新消息；分页/无限滚动为**计划**。
- 媒体懒加载 + 缩略图优先。
- 搜索已实现（FTS/LIKE + `/search`）；类型过滤、加载更多、关键词高亮已完成；实体格式高亮为计划。
- 贴纸转码结果缓存，重复访问直接命中。
