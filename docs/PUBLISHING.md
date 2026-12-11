# 发布与镜像构建

## 1. 发布前检查

- [ ] 清理本地缓存/数据：`make clean-local`；确认没有 `data/`、`.env`、`*.db`、`encryption.key`、媒体、代理配置。
- [ ] 机密扫描：`grep -rniE "bot_token|api_hash|password|BEGIN (RSA|OPENSSH)"`，确认只有示例/测试占位。
- [ ] 版本一致：`pyproject.toml`、`src/tgvault/__init__.py`、`frontend/package.json`、`CHANGELOG.md`、`web/app.py`。
- [ ] 全量验证：`make check`（compile + pytest + 前端构建）、ruff、mypy、pip-audit 与 `scripts/verify-local.sh`。
- [ ] Docker 实机构建与首次启动验证（本环境无 Docker 时无法替代）。
- [ ] 确认 `BOT_API_REF`（当前默认固定 `5df614c91dab8662cfbb24a501ec89949fdcfebb`；如需升级再改）。

## 2. 本地构建镜像

```bash
docker buildx build \
  --platform linux/amd64 \
  --build-arg BOT_API_REF=5df614c91dab8662cfbb24a501ec89949fdcfebb \
  -t tgvault:0.2.0 \
  --load .
```

- 群晖 `uname -m` 为 `x86_64` → `linux/amd64`；`aarch64/armv8l` → `linux/arm64`。
- 在 Apple Silicon 上构建 amd64 会走 QEMU，TDLib 编译很慢，建议 x86_64 Linux 构建。
- 构建需要访问 GitHub/apt/npm/pip；镜像体量较大，预留数 GB 磁盘。

导出/导入：

```bash
docker save tgvault:0.2.0 | gzip > tgvault-0.2.0-amd64.tar.gz
# 群晖 SSH：
sudo docker load -i /volume1/docker/tgvault/tgvault-0.2.0-amd64.tar.gz
```

## 3. GitHub Actions 构建（GHCR）

`.github/workflows/docker.yml`：

- 触发：推送 `v*` 标签，或手动 `workflow_dispatch`。
- 产物：`ghcr.io/<owner>/<repo>:<semver>`、`latest`（标签构建）、`sha-*`。
- 默认 `linux/amd64`；手动触发时可填 `linux/amd64,linux/arm64`（arm64 很慢）。
- 可选仓库变量 `BOT_API_REF` 固定 bot-api 提交。

发布步骤：

```bash
git tag v0.2.0
git push origin v0.2.0
```

GitHub Actions 构建完成后，在群晖：

```bash
sudo docker pull ghcr.io/<owner>/<repo>:0.2.0
# 或公开包无需登录；私有包先 docker login ghcr.io
TGV_IMAGE=ghcr.io/<owner>/<repo>:0.2.0 \
  sudo -E docker compose -f docker-compose.nas.yml up -d
```

或使用本地导出镜像：

```bash
TGV_IMAGE=tgvault:0.2.0 \
  sudo -E docker compose -f docker-compose.nas.yml up -d
```

## 4. 群晖部署要点

- `docker-compose.nas.yml` 不含 `build`，避免 NAS 误构建；挂载 `/data` 持久化。
- 首次访问 `http://<NAS_IP>:8080/setup`，令牌见 `docker logs tgvault | grep -i setup_token`。
- 升级：拉取新标签/导入新镜像 → `docker compose -f docker-compose.nas.yml up -d`；先备份 `/data`。
- 反向代理：仅暴露 8080，HTTPS 终结在 Caddy/Nginx；确保 `X-Forwarded-Proto` 正确（CSRF Secure Cookie）。

## 5. 回滚

- 切回旧镜像标签（`TGV_IMAGE=...`）。
- 数据回滚使用 `/data/backups` 中的 SQLite 备份；确认 `encryption.key` 与备份同源。
