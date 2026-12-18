# shtools

服务器初始化与组件安装脚本合集。新脚本面向 Debian 13+、Ubuntu 24+；未来版本须通过仓库和依赖检查，不能仅按版本号宣称已验证。已有脚本的兼容范围以各自实现为准。

- `basic/`：单组件安装；`oneclick/`：组合入口；`preHeat/`（PreHeat）、`scp/`（SuperCachePrep）：历史专用场景，均已于 2026-12-18 正式归档，演进平台为 `WarmFleet`（既有脚本仅保留留档）。
- `wget.txt`：远程执行命令索引；`README.md`：当前使用说明；`ROADMAP.md`：验证及待办状态。
- 安装脚本使用 Bash，先检查系统与权限，再修改服务器。Caddy 使用官方 stable APT 源和官方默认目录、用户及 systemd 服务。PostgreSQL 使用 PGDG 官方稳定源，安装逻辑统一维护在 `basic/pg.sh`（支持 17/18/19，可通过参数、`PG_VERSION` 环境变量或交互菜单选择，固定所选大版本并安装该大版本官方最新稳定补丁）；`basic/PG17.sh`、`basic/PG18.sh` 保留为独立薄包装入口，拉取前者后执行。验证入口：`python3 tests/pg-install.py`。
- 本地审查不得执行真实安装；使用 `bash -n` 和隔离的命令模拟验证，真实安装须在获授权的 Linux 测试机进行。
- 临时验证文件放 `.tmp/<task-slug>/`。修改单个组件时不顺带修改其他脚本。

- Docker 的安装逻辑统一维护在 `basic/docker.sh`；`basic/docker-compose.sh` 保留为可单独下载的组合入口，拉取前者后执行。按 Debian／Ubuntu 选择 Docker 官方 stable 源，动态安装最新 Engine、CLI、containerd、Buildx 和 Compose 插件，不固定大版本、不安装独立 `docker-compose`、不修改 shell 配置或 SSH 包锁定。安装验证成功后默认创建权限为 `600` 的空 `/root/docker-compose.yml`，已有文件保留内容和权限，不启动业务容器。验证入口：`python3 tests/docker-install.py`。

- Python 使用 Astral uv 和预编译发行包，公共解释器在 `/opt/shtools-python`，默认命令在 `/usr/local/bin`；保留 `/usr/bin/python3`。验证入口：`python3 tests/python-install.py`。

- Redis 使用 `packages.redis.io/deb` 官方签名 APT 源，动态安装最新稳定版 `redis`、`redis-server`、`redis-tools`（不固定大版本），启用 `redis-server` systemd 服务并保持默认本机监听（`127.0.0.1:6379`）。验证入口：`python3 tests/redis-install.py`。
