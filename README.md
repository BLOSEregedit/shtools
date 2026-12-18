# shtools

面向 Debian 13+、Ubuntu 24+ 生产服务器的纯部署初始化脚本合集。所有核心组件均走官方签名 APT 源（Python 走 Astral uv 预编译包），不执行全系统 `upgrade`、不锁 SSH、不强制自动重启，不做服务器线上编译或开发环境配置。

> 历史说明：`preHeat/`（PreHeat）与 `scp/`（SuperCachePrep）已于 2026-12-18 正式归档，演进平台为 `WarmFleet`；既有脚本仅保留留档。

## 脚本矩阵

### 1. 网络诊断与系统基建

- **`basic/mirror.sh`**：将 Debian 13+ / Ubuntu 24+ 系统基础源统一收敛为标准 DEB822 格式（自动区分 Ubuntu `amd64` 与 `arm64` 的 `ubuntu-ports`），默认切换为操作系统官方原版源（`official`），可选国内镜像（`tuna` 清华、`ustc` 中科大、`aliyun` 阿里云、`tencent` 腾讯云，仅建议国内服务器）。仅修改系统基础源，不改动第三方组件源；修改前自动备份，`apt-get update` 失败时自动回滚。
- **`basic/tools.sh`**（兼容入口 `basic/curl-mtr-dig.sh`）：通过发行版官方源按需安装 CDN 与网络链路诊断工具（`curl`、`wget`、`mtr`、`dig`、`openssl`、`whois`、`nc`、`tcpdump`、`jq`，可传参单选，不传参默认全装）；日常服务器监控由 Beszel 承担，本包不包含资源监控组件。
- **`basic/utils.sh`**：通过发行版官方源按需安装常用文件与本地数据工具（`unzip`、`rsync`、`sqlite3`，可传参单选，不传参默认全装）。
- **`basic/bbr.sh`**（兼容入口 `basic/BBRv3.sh`）：面向 `amd64` 服务器，自动按 CPU 指令集级别通过 XanMod 官方 HTTPS 源安装适配内核（`x64v4` 自动映射 `x64v3`，`x64v1` 自动切 LTS 分支），写入独立 `/etc/sysctl.d/99-shtools-bbr.conf`（不覆盖 `/etc/sysctl.conf`）。默认不自动重启，显式传入 `--reboot` 才在安装完成后重启。

```bash
sudo bash ./basic/mirror.sh              # 默认切回 Debian / Ubuntu 官方原版源
sudo bash ./basic/mirror.sh tuna         # 仅国内服务器：切清华源（可选 ustc/aliyun/tencent）
sudo bash ./basic/tools.sh curl wget mtr dig
sudo bash ./basic/utils.sh unzip sqlite3
sudo bash ./basic/bbr.sh                 # 默认不重启，适合组合命令
sudo bash ./basic/bbr.sh --reboot        # 安装后自动重启生效
```

### 2. 容器与网关

- **`basic/docker.sh`**（兼容入口 `basic/docker-compose.sh`）：按 Debian／Ubuntu 配置 Docker 官方 stable 源，动态安装最新稳定版 `docker-ce`、`docker-ce-cli`、`containerd.io`、`docker-buildx-plugin`、`docker-compose-plugin`。验证成功后默认创建权限 `600` 的空 `/root/docker-compose.yml`（已有文件原样保留）。官方依据：[Debian](https://docs.docker.com/engine/install/debian/) 、[Ubuntu](https://docs.docker.com/engine/install/ubuntu/) 。
- **`basic/caddy.sh`**：配置 Caddy 官方 stable 源（Cloudsmith），安装最新稳定 Caddy 2 并启用 systemd 服务，保留默认目录 `/etc/caddy/Caddyfile` 与 `/usr/share/caddy`。官方依据：https://caddyserver.com/docs/install#debian-ubuntu-raspbian 。

```bash
sudo bash ./basic/docker.sh
sudo bash ./basic/caddy.sh
```

### 3. 数据库与缓存

所有多版本数据库脚本均支持**位置参数**、`--version`、**环境变量**（命令行优先）及**交互终端菜单**，固定所选大版本通道并安装该通道官方最新稳定补丁；SQLite 无需独立服务，使用 `tools.sh` 中的 `sqlite3` CLI 即可。

- **`basic/pg.sh`**（兼容入口 `PG17.sh`、`PG18.sh`）：PGDG 官方源，支持 `17` / `18` / `19`（非交互必须指定版本，命令行参数优先于 `PG_VERSION`）。默认 `main` 集群、`5432` 端口、不开启远程访问。官方依据：https://www.postgresql.org/download/linux/debian/ 。
- **`basic/redis.sh`**：`packages.redis.io/deb` 官方源，动态安装最新稳定版 `redis`、`redis-server`、`redis-tools`（排除 alpha / beta / rc / milestone），保持默认本机 `127.0.0.1:6379` 监听。官方依据：https://redis.io/docs/latest/operate/oss_and_stack/install/archive/install-redis/install-redis-on-linux/ 。
- **`basic/mongo.sh`**（兼容入口 `basic/mongoDB.sh`）：MongoDB 官方源，支持社区版 `8.0`（默认 LTS）与 `7.0`（`MONGO_VERSION`），启用 `mongod` 服务并保持默认本机 `127.0.0.1:27017`。官方依据：https://www.mongodb.com/docs/manual/tutorial/install-mongodb-on-ubuntu/ 。
- **`basic/mysql.sh`**：Oracle 官方 `repo.mysql.com` 签名源（全程无交互跳过 `mysql-apt-config` 弹窗），支持 `innovation`（默认最新 9.x）与 `8.4`（LTS，`MYSQL_VERSION`），保持默认 `127.0.0.1:3306`。官方依据：https://dev.mysql.com/doc/mysql-apt-repo-quick-guide/en/ 。
- **`basic/couchbase.sh`**：Couchbase 官方源社区版 `couchbase-server-community`，支持 `8.0`（默认）与 `7.6`（`COUCHBASE_VERSION`），启用 `couchbase-server` 服务，通过 `8091` 端口完成初始化。官方依据：https://docs.couchbase.com/server/current/install/ubuntu-debian-install.html 。

```bash
# 主力数据库与缓存
sudo bash ./basic/pg.sh 19          # 或 PG_VERSION=18 bash ./basic/pg.sh
sudo bash ./basic/redis.sh

# 扩展数据库（省略参数默认装最新稳定大版本）
sudo bash ./basic/mongo.sh          # 默认 8.0；可选 7.0
sudo bash ./basic/mysql.sh          # 默认 innovation（最新 9.x）；可选 8.4
sudo bash ./basic/couchbase.sh      # 默认 8.0；可选 7.6
```

### 4. 运行时（按需）

- **`basic/go.sh`**：通过 `go.dev/dl/?mode=json` 查询官方最新稳定版（排除 beta / rc），下载对应架构（`amd64` / `arm64`）预编译包并严格校验官方 SHA256，安装至 `/usr/local/go` 并在 `/usr/local/bin/` 提供 `go` / `gofmt`；已是最新稳定版直接跳过，高于官方版本拒绝降级。官方依据：https://go.dev/doc/install 。
- **`basic/python.sh`**：通过 Astral `uv` 获取最新稳定预编译 CPython 安装到 `/opt/shtools-python/`，在 `/usr/local/bin/` 提供 `python` / `python3` / `uv` / `uvx` 并备份原入口，不修改 `/usr/bin/python3`。官方依据：https://docs.astral.sh/uv/guides/install-python/ 。

```bash
sudo bash ./basic/go.sh
sudo bash ./basic/python.sh && hash -r
```

## 本地验证

完整安装与开机启动行为须在对应 Linux 测试机验收，开发机（macOS）仅执行语法检查与隔离命令模拟测试：

```bash
bash -n basic/*.sh
bash tests/caddy-candidate.sh
for t in tests/*-install.py; do python3 "$t" || exit 1; done
```

## 相关文档

- [远程执行命令索引](wget.txt)
- [项目进度与验证快照](ROADMAP.md)
- [服务器部署重构方案](docs/plans/2026-12-18-server-deploy-refactor.md)
