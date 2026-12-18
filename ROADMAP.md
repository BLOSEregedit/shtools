# 当前进度

## 进行中

- Docker Engine + Compose 官方稳定源脚本已完成本地隔离验证；待 Debian 13、Ubuntu 24.04／26.04 实机验收包安装、Docker 网络、服务与开机启动。未来系统及架构以官方仓库可用性为准，未在用户服务器执行安装。

- Python uv 预编译安装脚本已完成本地模拟验证；待 Debian 13、Ubuntu 24.04／26.04 实机验收官方下载安装、普通用户访问、默认命令与终端路径缓存。未在用户服务器安装。

- Redis 官方稳定源安装脚本（`basic/redis.sh`）已完成本地隔离验证；待 Debian 13／Ubuntu 24.04／26.04 目标系统实机验收官方包安装、`redis-server` 服务、`redis-cli ping` 与重启后的开机启动。未在用户服务器执行安装。

- PostgreSQL 17／18／19 统一安装脚本（`basic/pg.sh`）及 `PG17.sh`／`PG18.sh` 兼容包装入口已完成本地模拟验证；待 Debian 13／Ubuntu 目标系统实机验收官方包安装、默认集群、补丁重跑和重启后的开机启动。本次未访问或安装生产数据库。

- Caddy 2 官方稳定源安装脚本已编写；待 Debian 13、Ubuntu 24.04／26.04 等目标系统实机验收。检查首次安装、重复运行、系统升级、默认目录、版本来源和服务状态；未来发行版另行验证。

## 最近完成

- 2026-12-18 12:40 标注 `PreHeat`（`preHeat/`）与 `SuperCachePrep`（`scp/`）已于 2026-12-18 正式归档，演进的最新版本程序平台为 `WarmFleet`；保留既有脚本不作改动，同步更新 `AGENTS.md`、`README.md` 与 `wget.txt`。

- 2026-12-18 11:49 新增 `basic/redis.sh`，使用 Redis 官方签名 APT 源（`packages.redis.io/deb`）动态安装最新稳定版 `redis`、`redis-server` 和 `redis-tools`，排除预发行与 milestone 版本，保留默认本机监听并验证 `redis-server` 服务、`redis-cli ping` 及运行版本；新增 `tests/redis-install.py`，同步 `AGENTS.md`、`README.md` 与 `wget.txt`。

- 2026-12-18 11:41 合并 PostgreSQL 安装逻辑到统一入口 `basic/pg.sh`，新增 PostgreSQL 19 支持（共支持 17／18／19，固定所选大版本并安装官方源最新稳定补丁），支持位置参数、`--version`、`PG_VERSION` 环境变量与交互终端菜单选择（非交互未指定版本直接拒绝）；将原有 `basic/PG17.sh`、`basic/PG18.sh` 改为薄包装入口；同步 `tests/pg-install.py`、`AGENTS.md`、`README.md` 与 `wget.txt`。

- 2026-11-20 16:34 Docker 安装入口按 Debian／Ubuntu 配置官方 stable 签名源，动态选择五个组件的最新稳定包，不固定大版本；组合入口调用统一安装逻辑。按用户最新要求，验证安装成功后默认创建权限为 `600` 的空 `/root/docker-compose.yml`，已有文件保留内容、权限和修改时间；移除新增 SSH 包锁定、独立 Compose 和 shell 配置行为，保留冲突、失败及实际版本检查，同步 README、AGENTS 与 wget 命令索引。

- 2026-09-29 14:40 新增 `basic/python.sh`，获取最新 uv 和可下载的最新普通 CPython 稳定版，备份后设置 `/usr/local/bin` 默认命令并在末尾输出版本；同步文档与当前目录 wget 入口。

- 2026-09-29 14:23 Caddy、PG17、PG18 下载命令去掉 `cd /root` 和外层括号，统一在当前目录保存并执行；同步 README，安装脚本不变。
- 2026-09-29 14:21 新增 `basic/PG17.sh`、`basic/PG18.sh`，使用 PGDG 官方签名源和固定大版本包；同步 README、AGENTS 和 wget 命令索引，提供独立下载入口。

## 最近验证

- 2026-12-18 11:49 `bash -n basic/redis.sh`、`git diff --check` 及 `python3 tests/redis-install.py` 的 38 个隔离模拟场景通过，覆盖 Debian／Ubuntu 24／26、arm64、重复运行、大输出、冲突包（valkey／redis-stack）与重复源拦截、预发行（beta／rc／milestone）与降级拒绝、版本不一致与下载／安装／服务／ping／运行版本失败路径。未进行 Linux 实机安装。

- 2026-12-18 11:41 `bash -n basic/pg.sh basic/PG17.sh basic/PG18.sh`、`git diff --check` 及 `python3 tests/pg-install.py` 的 70 个隔离模拟场景通过，覆盖 PG 17／18／19 首次安装、补丁重跑、大输出、冲突与失败路径、位置参数／`--version`／`PG_VERSION`／参数优先于环境变量／`--help`／非交互缺失拒绝／非法参数拒绝、真实 PTY 交互选择及 `PG17.sh`／`PG18.sh` 薄包装入口。未进行 Linux 实机安装。

- 2026-11-20 16:34 两个 Docker 脚本 `bash -n`、`git diff --check` 及 `python3 tests/docker-install.py` 的 45 个隔离模拟场景通过；新增验证空文件创建和 `600` 权限、重跑与已有文件内容／权限／修改时间保留、有效链接保留及目录／无效链接失败，原有安装和入口场景全部通过。未进行 Linux 实机安装。

- 2026-11-20 16:21 两个 Docker 脚本 `bash -n`、`git diff --check` 及 `python3 tests/docker-install.py` 的 41 个隔离模拟场景通过，覆盖 Debian／Ubuntu 选源、arm64、重复运行、跨大版本候选、大输出、冲突与不支持系统、预发行／空候选／降级拒绝、下载／安装／服务失败、Engine／Compose 版本不一致、组合入口 curl／wget 下载和失败传播。只读获取 Debian trixie、Ubuntu noble／resolute 的官方 amd64 stable 索引，均包含全部五个包；未执行 Linux 实机安装或容器运行验收。

- 2026-09-29 14:40 `bash -n basic/python.sh`、差异检查及 `python3 tests/python-install.py` 的 15 个隔离模拟场景通过，涵盖新装/重跑、入口备份、数值版本排序、排除预发布与 free-threaded、下载/安装/验证失败、虚拟环境拒绝、Debian/Ubuntu 版本门禁；真实 uv 无 HOME 环境下的发行目录查询成功。未进行 Linux 实机安装。

- 2026-09-29 14:21 两个 PG 脚本 Bash 语法及差异检查通过；`python3 tests/pg-install.py` 的 32 个隔离命令模拟场景通过，包括首次安装、重复运行、大输出、错误/预发行/非官方候选、禁止降级、其他集群/元包、源/安装/服务失败和运行版本不一致。两份脚本仅 PG_MAJOR 不同。Docker 服务不可用，未进行 Linux 实机安装。

- 2026-09-23 15:57 候选读取回归检查通过：大输出不再断管、APT 查询失败仍中止、无候选与空输出不误判成功；Bash 语法和差异检查通过。未宣称 Linux 完整安装已验收。
- 2026-09-23 15:56 用户 Ubuntu 26.04.1 日志确认系统更新、依赖安装和官方源索引成功，候选版本读取行失败。本地复现旧管道在大输出下返回 SIGPIPE／141；修复为完整读取后解析。真实服务器日志未记录退出码，因此实机根因及安装完成仍待修复后回读确认。
- 2026-09-23 15:39 `bash -n` 与 `git diff --check` 通过；隔离提取的系统版本检查通过 9 组模拟输入（Debian 13／14、Ubuntu 24.04／25.10／26.04 放行；旧版本、其他发行版和非法版本拒绝）。macOS 上完整脚本在修改前拒绝执行。未测试 APT 安装及 systemd，Docker 服务不可用，实机验收仍待完成。
- 2026-09-23 15:37 已读取 Caddy 官方安装说明及 Cloudsmith 源文件，确认 stable 仓库采用 Debian `any-version`；这不代表所有目标系统已安装验收。
