# shtools

服务器脚本合集：`basic/` 为单组件脚本，`oneclick/` 为组合入口，`preHeat/`（PreHeat）与 `scp/`（SuperCachePrep）为历史专用部署（均已于 2026-12-18 正式归档，演进平台为 `WarmFleet`，既有脚本仅保留留档）。命令索引见 `wget.txt`，进度和验证边界见 `ROADMAP.md`。

## Docker Engine + Docker Compose 官方稳定版

`basic/docker.sh` 面向使用 systemd 的 Debian 13+、Ubuntu 24+ 服务器，以 root 执行。按实际系统选择 Docker 官方 Debian 或 Ubuntu stable APT 源和当前架构、发行版代号；官方必须仍提供相应包，未来发行版不能仅凭版本检查视为已验证。

每次执行从官方签名 stable 索引动态选择最新的 `docker-ce`、`docker-ce-cli`、`containerd.io`、`docker-buildx-plugin` 和 `docker-compose-plugin`，不固定 Docker 或 Compose 的大版本、补丁版本，也不设置 APT hold 或 pin。下载时使用本次查询得到的精确版本，避免其他源或已安装版本抢占候选。安装后核对全部包版本、Docker 服务及开机启动、实际 Engine 版本、Compose 和 Buildx 命令。

以 root 在服务器当前目录下载并执行组合入口：

```bash
wget --https-only -O docker-compose-install.sh https://raw.githubusercontent.com/BLOSEregedit/shtools/main/basic/docker-compose.sh && bash ./docker-compose-install.sh
```

`basic/docker-compose.sh` 保留原组合入口，只下载并执行同仓库的 `basic/docker.sh`，使用 curl 或 wget，不需要克隆整个仓库。单组件入口也安装完整的 Engine 和 Compose 插件；管理项目使用 `docker compose`，不再额外安装独立的 `docker-compose`，不修改 `.bashrc`。

安装验证成功后，默认创建权限为 `600` 的空 `/root/docker-compose.yml`；已有文件的内容、权限和修改时间保持原样。路径为目录或无效链接时返回失败。文件初始为空，需要先写入服务配置，再执行 `cd /root && docker compose up -d`；安装脚本不会启动业务容器。已安装 Docker、只需手动创建文件时，以 root 执行 `touch /root/docker-compose.yml`，已有文件的内容不会清空。

脚本不执行全系统升级、不锁定 SSH 等软件包、不卸载冲突包或删除容器数据。检测到发行版自带的 Docker／containerd／runc、不同的 `docker.list` 或另一份 Docker 源时，在安装前停止，交由人工核对；重复执行本脚本生成的同一配置可以更新到当时最新稳定版，已有版本更高时不自动降级。已有旧脚本创建的包锁定、独立程序或 shell 配置不自动清理。

源、签名、下载、安装或服务验证失败会返回非零，不打印安装成功；已完成的包或软件源修改不会自动回滚。安装、更新 Docker 可能重启容器服务，已有业务应安排维护窗口。脚本不会创建业务容器，也不会修改 Docker daemon 配置；Docker 自身会按默认行为管理容器网络。

官方依据：[Debian 安装](https://docs.docker.com/engine/install/debian/) 、[Ubuntu 安装](https://docs.docker.com/engine/install/ubuntu/) 、[Compose 插件](https://docs.docker.com/compose/install/linux/) 。

## Caddy 2 官方稳定版

`basic/caddy.sh` 面向使用 systemd 的 Debian 13+、Ubuntu 24+ 服务器，以 root 执行。版本号通过检查不等于该版本已实机验证；系统仓库必须仍能正常更新，官方仓库必须提供当前架构的包。

脚本依次执行：严格检查软件索引更新结果、`apt-get upgrade -y` 常规升级、安装依赖、添加 Caddy 官方 stable 源、从该源下载最新 Caddy 2 包、安装并验证版本、配置及 systemd 状态。保持官方默认目录、运行用户与配置；现有配置文件冲突时保留原文件。官方依据：https://caddyserver.com/docs/install#debian-ubuntu-raspbian 。

在已上传脚本的服务器上执行：

```bash
sudo bash ./basic/caddy.sh
```

GitHub 下载入口见 `wget.txt`。下载命令直接在当前目录保存并执行脚本，不自动切换目录。新机器未安装 wget 时，可上传脚本后执行以上命令。

重复执行仍会更新系统，并将 Caddy 更新至官方稳定源最新的 2.x 版本；高于候选版本时不自动降级。系统升级及软件安装可能重启服务，适用于新机器初始化，已有业务的机器需安排维护窗口。脚本不执行发行版升级、不自动重启机器，也不修改站点、防火墙、DNS 或 SSH 配置。

安装失败会返回非零状态；已完成的系统升级不会自动回滚。源不可用、签名失败、架构无包、配置校验失败或服务启动失败时，按输出排查，不会退回系统旧版 Caddy。端口占用也可能导致默认服务启动失败。

## PostgreSQL 17 / 18 / 19 官方稳定版

`basic/pg.sh` 为统一安装入口，支持 PostgreSQL `17`、`18`、`19`，固定所选大版本并安装官方源中该大版本的最新稳定补丁及客户端，不使用跟随新大版本的 `postgresql` 元包。适用系统与权限要求同上；PGDG 必须仍支持实际发行版代号和架构。

```bash
# 推荐：参数或环境变量无交互指定版本（适配命令生成器与自动化）
sudo bash ./basic/pg.sh 19
sudo bash ./basic/pg.sh --version 18
sudo PG_VERSION=17 bash ./basic/pg.sh

# 交互终端下不传参数时，脚本会提示选择 17 / 18 / 19
sudo bash ./basic/pg.sh
```

命令行参数优先于 `PG_VERSION` 环境变量；非交互环境（无 TTY）未指定版本时直接报错退出，避免误装。原有的 `basic/PG17.sh` 和 `basic/PG18.sh` 保留为薄包装入口，分别下载并调用 `basic/pg.sh 17` / `18`，兼容既有下载命令。

脚本更新 APT 索引、安装基础依赖、配置 PGDG 官方签名源；从隔离的官方索引下载指定版本的服务端和客户端包，再安装依赖。不会执行全系统 `upgrade`。APT 包安装可能重启已有同大版本数据库，重复执行需安排维护窗口。

默认使用 `main` 集群、端口 `5432`、系统用户 `postgres`，配置位于 `/etc/postgresql/<major>/main/`，数据位于 `/var/lib/postgresql/<major>/main/`。通过 `postgresql.service` 的 auto 集群机制启用开机启动，验证实际集群服务和 SQL 返回的运行版本。不会创建业务账号或数据库、修改认证/远程监听、防火墙或迁移数据。

只用于空机器，或同大版本默认集群的重复安装/补丁更新。检测到另一大版本服务端、跟随大版本的元包、非默认集群/端口或冲突的 PGDG 源时停止；不删除集群、不跨大版本升级、不自动降级。不要在同一台机器上依次执行两个脚本。源不可用、签名或依赖失败时中止，不回退到 Debian 自带旧包；已完成的包和源配置修改不会自动回滚。自定义或停止自动启动的集群需要人工处理。

官方依据：https://www.postgresql.org/download/linux/debian/ 。仓库支持和包版本在执行时核对，模拟测试不等于目标系统实机安装验证。

## Redis 官方稳定版

`basic/redis.sh` 面向使用 systemd 的 Debian 13+、Ubuntu 24+ 服务器，以 root 执行。配置 Redis 官方签名 APT 源（`packages.redis.io/deb`），每次从隔离的官方索引动态选择最新稳定版 `redis`、`redis-server` 和 `redis-tools`，排除 alpha/beta/rc/milestone 预发行版本，不固定大版本或补丁版本。

```bash
sudo bash ./basic/redis.sh
```

脚本不执行全系统升级，不自动卸载冲突服务（检测到 `valkey-server`、`redis-stack-server`、不同的 `redis.list` 或重复 `packages.redis.io` 源时中止交由人工核对），已安装版本高于候选时不自动降级。安装后启用并校验 `redis-server` 服务、`redis-cli ping` 返回 `PONG` 以及运行版本与安装包一致。默认配置文件为 `/etc/redis/redis.conf`，保持官方默认仅本机监听（`127.0.0.1:6379`），不开启远程访问，不修改认证密码或防火墙。

官方依据：https://redis.io/docs/latest/operate/oss_and_stack/install/archive/install-redis/install-redis-on-linux/ 。

## Python 最新稳定版（uv 预编译安装）

`basic/python.sh` 面向 Debian 13+、Ubuntu 24+，以 root 执行。脚本从 Astral 官方安装入口获取最新稳定 uv，再从该版本内置的当前平台发行目录中选择最新普通 CPython 稳定版，排除 alpha/beta/rc 和 free-threaded 变体。不进行源码编译、不执行全系统升级，不安装项目依赖。

```bash
sudo bash ./basic/python.sh && hash -r
```

Python 来源为 Astral `python-build-standalone` 预编译发行包，不是 Python 软件基金会发布的 Linux APT 包。版本以最新 uv 的可下载目录为准，可能晚于 Python 官网刚发布的新版本；失败不会回退到旧系统 Python。安装前隔离已有 uv 配置、镜像和项目版本设置，下载使用公开官方渠道；依赖私有代理或特殊证书的网络需要另外处理。

Python 安装在 `/opt/shtools-python/`，uv/uvx 安装在 `/usr/local/bin/`。`python`、`python3` 和对应的 `python3.x` 命令指向新解释器；原有入口备份到 `/var/backups/shtools-python/entrypoints.*`。默认命令依赖 `/usr/local/bin` 在 PATH 中优先于系统目录，不修改 `/usr/bin/python3`、shell 配置、现有虚拟环境或服务配置。应退出虚拟环境后安装；自定义 alias、function 或更靠前的版本管理器可以覆盖默认命令。

脚本先验证 Python 版本、关键标准库和非 root 用户可执行性，再切换入口。最后检查并输出 `python --version` 与 `python3 --version`；下载命令附带 `hash -r`，清除调用终端缓存的旧命令路径。

重复执行会重新获取最新 uv 和最新可下载 Python 稳定版，可能跨 Python 次版本。旧解释器保留，项目需要固定版本时继续使用其虚拟环境或解释器绝对路径。切换后失败不自动回滚；需要恢复时，根据输出的备份目录恢复已有入口，`previously-absent.txt` 记录安装前不存在的入口。uv 使用自定义 Python 目录时，后续管理这些版本需设置 `UV_PYTHON_INSTALL_DIR=/opt/shtools-python`。

官方依据：https://docs.astral.sh/uv/guides/install-python/ 。完整 Linux 安装验收情况见 ROADMAP。

## 本地验证

```bash
bash -n basic/docker.sh
bash -n basic/docker-compose.sh
python3 tests/docker-install.py
bash -n basic/caddy.sh
bash tests/caddy-candidate.sh
bash -n basic/pg.sh
bash -n basic/PG17.sh
bash -n basic/PG18.sh
python3 tests/pg-install.py
bash -n basic/python.sh
python3 tests/python-install.py
bash -n basic/redis.sh
python3 tests/redis-install.py
```

完整安装与开机启动行为需要在对应 Linux 虚拟机验证，不能在开发用 macOS 上运行安装脚本。
