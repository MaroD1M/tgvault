# 运维手册

## 1. 进程与健康

单容器内 supervisord 守护主进程 `uvicorn`（8080）；Local Bot API Server（8081，仅内部）由应用
按数据库中的凭据**托管为子进程**，可热重启（改设置无需重启容器）。
同一时间仅运行一个 Bot；可在设置中更换 Bot Token / API 凭据（热重启 bot-api，历史归档保留，新消息由新 Bot 接收）。

```bash
docker compose ps
docker compose logs -f tgvault
curl -fsS http://127.0.0.1:8080/healthz
# {"status":"ok","db":true,"bot_api":true}
```

健康检查项：数据库连通（`db`）、Local Bot API 子进程是否运行（`bot_api`）。
当前**没有** worker 心跳与磁盘余量字段（计划）。

### 1.1 日志

- 应用/uvicorn：`docker compose logs -f tgvault`（群晖 Container Manager 的「日志」）；
- supervisord：`/data/logs/supervisord.log`；
- Local Bot API：`/data/logs/bot-api.log`；设置页「连接测试」会显示最近错误及该路径。
- bot-api 退出时应用日志会出现 `bot_api_exited`，包含返回码与脱敏后的错误摘要。
- bot-api 意外退出会按 5–60s 退避自动重启；凭据/格式/代理配置错误不重启。
- 数据库自检：`docker compose exec tgvault tgvault db check`（integrity_check + foreign_key_check）。
- `/healthz` 额外返回 `worker_last_seen` 与 `disk{total,free}`。

## 2. 目录与持久化

```
/data/
├── db/tgvault.db        # SQLite（唯一数据库）
├── media/{blobs,thumbs,stickers,tmp}
├── encryption.key       # 加密密钥（务必与备份同存）
├── logs/
└── backups/
```

`docker-compose.yml` 将宿主机 `./data` 挂到 `/data`。**不要**把 `data/` 提交到版本库。

## 3. 备份与恢复（SQLite）

```bash
# 创建备份（默认 /data/backups/tgvault-<UTC>.tar.gz）
docker compose exec tgvault tgvault backup create
docker compose exec tgvault tgvault backup create /data/backups/custom.tar.gz

# 恢复（默认目标 /data；默认拒绝覆盖已有同名文件，需显式 --force）
docker compose exec tgvault tgvault backup restore /data/backups/<file>.tar.gz
docker compose exec tgvault tgvault backup restore /data/backups/<file>.tar.gz --target /data-restore
```

- 归档内容：SQLite `VACUUM INTO` 一致性快照 `db/tgvault.db`、`media/`、`encryption.key`（存在时）、
  `config/sanitized.json`、`manifest.json`。
- 恢复会校验成员路径，拒绝绝对路径/`..`/链接/特殊文件；先解到临时目录再复制。
- 运行镜像未预装 `sqlite3` CLI；如需手动快照可在宿主机执行 `VACUUM INTO`。
- 建议：每日备份、加密后异地保存、定期恢复演练（`encryption.key` 必须同备份妥善保存）。

## 4. 导出

```bash
docker compose exec tgvault tgvault db export --json /data/backups/export.json
docker compose exec tgvault tgvault db export --html /data/backups/export.html
docker compose exec tgvault tgvault db export --package /data/backups/export.zip
docker compose exec tgvault tgvault db export --stickers /data/backups/stickers.zip
docker compose exec tgvault tgvault db export --stickers /data/backups/stickers-gif.zip --gif
```

- JSON 含消息与媒体元数据；HTML 为自包含只读页（文本已转义）。
- `--package` 生成 ZIP：`export.json`、`export.html`（相对媒体路径）、`media/<id>.<ext>` 与 `manifest.json`；
  缺失/未就绪媒体会跳过并在 manifest 计数。
- 仅打包 `status=ready` 且文件存在的媒体；文件名由媒体 id/扩展名生成，不使用用户文件名。
- `--stickers` 仅导出 ready 贴纸；`--gif` 尝试 webm/webp/tgs→GIF，工具缺失时回退原文件并在 manifest 计数。
- `tgvault db import --json FILE` / `--package FILE`：导入消息与媒体；去重、逐条容错。
- 定时备份：设置页「存储备份」可配置间隔与保留数；runtime 每 60s 检查执行。

## 5. 升级

```bash
git pull
docker compose build --pull
docker compose up -d
docker compose exec tgvault tgvault db upgrade   # 或启动时自动
```

- 升级前**先备份**；数据库迁移只前进不回滚，必要时用备份恢复。
- 已内置 Alembic `0001_initial` 与启动桥接：空库 `upgrade head`；旧库（无 `alembic_version`）会先
  `create_all` + 幂等补列/索引再 `stamp head`；已有版本执行 `upgrade head`。
- 无 `alembic.ini` 的旧镜像仍回退 `create_all + 补列/索引`；无论哪条路径都建议先备份。
- 回滚：切回旧镜像 + 用对应备份恢复。

## 6. 数据库维护

### SQLite

`sqlite3` CLI 未随镜像安装，可在宿主机执行：

```bash
sqlite3 /path/to/data/db/tgvault.db "PRAGMA integrity_check;"
sqlite3 /path/to/data/db/tgvault.db "VACUUM;"
```

> `tgvault db check` 尚未实现（计划）。

## 7. 磁盘与清理

- 监控 `/data` 使用率；`max_disk_mb` 达到阈值会阻止新下载并标记 media failed（不删除已有文件）。
- 清理临时文件：`tgvault media gc --tmp` 已实现（会清理 `media/tmp` 下所有内容，暂无 >24h 过滤）。
- 清理孤儿 blob（无引用）：`tgvault media gc --orphans --dry-run` 先预览，确认后 `--orphans` 删除；
  仅处理 `media/blobs/*`，不影响被 `media.sha256` 引用的文件。

## 8. 故障排查

| 症状 | 排查 |
|---|---|
| 大文件失败 | 确认 bot 走的是 `127.0.0.1:8081` 且 `bot_api.local=true`（上限 2000MB）；查看日志 `local bot api` |
| 贴纸不显示 | 检查 `tgs` 转码日志、`rlottie` 是否加载；看 `media/stickers/` |
| `429 retry_after` | Bot API 限流；等待 `retry_after` 秒并自动退避，勿频繁手动重试 |
| DB 锁 | SQLite 确保单写队列 + WAL；减少并发，必要时错峰重试 |
| 端口占用 | 改 `web.port`；8081 仅内部，冲突时改 `bot_api.port` |
| 内存高 | 下载/转码并发、`ffmpeg_threads` 已可配置；进程级池为计划，暂以降低并发数/重试频率缓解 |
| 配代理后 bot 连不上 Telegram | 确认镜像有 `proxychains4`、代理 URL/认证可用；看 bot-api 日志；代理失败时不会静默直连 |

### 8.1 连接方式（长轮询 / Webhook）

- 默认**长轮询**，无需公网入口。
- 可选 Webhook：需公网 HTTPS 域名与 TLS；调用 `setWebhook` 后由 Telegram 推送更新（计划支持）。

### 8.2 应用内代理

- 设置页 Telegram 区块可配置 `socks4/socks5/socks5h/http/https` 代理（可带账号密码），保存后热重启 bot-api。
- 实现：`proxychains4` 包裹 `telegram-bot-api`，仅其 Telegram 出站走代理；应用↔`127.0.0.1` 直连。
- 需要镜像含 `proxychains4`；代理 URL 加密入库，生成的 `/data/bot-api/proxychains.conf` 为 0600 明文。
- 该方式为实验性；若不稳定，改用网络层 VPN/透明代理或就近部署 bot-api。
- 二者不共存；切换时先删除另一方式的配置。

## 9. 安全运维

- 前置 Caddy/Nginx 做 HTTPS，仅暴露 8080。
- 修改默认密码。
- 定期 `pip-audit` / 镜像漏洞扫描。
- 日志脱敏检查：确保 token/密码未入日志；bot-api 日志在 `/data/logs/bot-api.log`。

## 10. 监控建议

- `/healthz` 探活（Docker healthcheck 已内置）。
- 指标（后续可加 Prometheus）：下载队列长度、失败率、429/限流次数、磁盘用量。
- 告警：磁盘 >85%、连续下载失败、Local Bot API 不可达。
