# shtools ROADMAP

> 本项目进度快照源；同一事项只留一个当前状态，历史「下一步」不构成授权。

## 当前阶段

纯服务器部署脚本体系重构与目录规范化完成，所有核心与扩展组件脚本已通过本地隔离模拟验证，待 Linux 实机验收与静态前端一键命令生成器建设。

## 进行中

- Debian 13、Ubuntu 24.04／26.04 目标系统实机验收：覆盖 Docker、Caddy 2、PostgreSQL 17/18/19、Redis、MongoDB 8.0/7.0、MySQL 8.4/innovation、Couchbase 8.0/7.6、Python（uv）、tools 与 BBRv3 的官方源包安装、服务运行与重启后开机启动。本次均未在生产服务器执行安装。

## 待办

- 设计并实现静态前端一键命令生成器页面（勾选组件与数据库大版本，生成单行无交互 Shell 命令）。
- 按需补充 UFW + Fail2ban 安全加固脚本（`basic/firewall.sh`）。

## 阻塞与待确认

- 无

## 最近完成

- 2026-12-18 12:59：按纯服务器部署定位完成目录架构规范化（更新 `.gitignore`、新增 `docs/plans/2026-12-18-server-deploy-refactor.md`、按规范重排 `AGENTS.md` / `README.md` / `ROADMAP.md` / `wget.txt`）；去掉 `basic/caddy.sh` 的全系统 `upgrade`；新增 `basic/tools.sh`、`basic/bbr.sh`、`basic/mongo.sh`、`basic/mysql.sh`、`basic/couchbase.sh` 并将 `curl-mtr-dig.sh`、`BBRv3.sh`、`mongoDB.sh` 改为薄包装入口，配齐全部隔离模拟测试。
- 2026-12-18 12:40：同步更新 `AGENTS.md`、`README.md`、`wget.txt`，标注 `preHeat/`（PreHeat）与 `scp/`（SuperCachePrep）已于 2026-12-18 正式归档，演进平台为 `WarmFleet`（既有脚本原样保留留档）。
- 2026-12-18 11:49：新增 `basic/redis.sh` 与 `tests/redis-install.py`，使用 `packages.redis.io/deb` 官方签名源动态安装最新稳定版，保持默认本机监听并验证服务与 `redis-cli ping`。
- 2026-12-18 11:41：合并 PostgreSQL 安装逻辑到 `basic/pg.sh`（支持 17/18/19，参数/`PG_VERSION`/交互菜单），将 `PG17.sh`、`PG18.sh` 改为薄包装入口并更新 `tests/pg-install.py`。
- 2026-11-20 16:34：统一 Docker 官方稳定源安装入口 `basic/docker.sh` 与 `basic/docker-compose.sh` 薄包装，验证成功后默认创建权限 `600` 的空 `/root/docker-compose.yml`。
- 2026-09-29 14:40：新增 `basic/python.sh`，通过 Astral uv 获取最新预编译 CPython 并设置 `/usr/local/bin` 默认命令。

## 最近验证

- 2026-12-18 13:02：全量脚本语法 `bash -n basic/*.sh`、`git diff --check`、`tests/caddy-candidate.sh` 回归以及 5 套新增／重构模拟测试共 257 个场景全部通过（`tools` 22、`bbr` 41、`mongo` 87、`mysql` 56、`couchbase` 51）；未进行 Linux 实机安装。
- 2026-12-18 11:49：`bash -n basic/redis.sh`、`git diff --check` 及 `python3 tests/redis-install.py` 的 38 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-12-18 11:41：`bash -n basic/pg.sh basic/PG17.sh basic/PG18.sh`、`git diff --check` 及 `python3 tests/pg-install.py` 的 70 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-11-20 16:34：Docker 两个脚本 `bash -n` 与 `python3 tests/docker-install.py` 的 45 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-09-29 14:40：`bash -n basic/python.sh` 与 `python3 tests/python-install.py` 的 15 个隔离模拟场景通过。未进行 Linux 实机安装。
