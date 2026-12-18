# shtools 服务器部署脚本重构与升级方案

- 状态：已完成（2026-12-18）
- 定位：面向 Debian 13+ / Ubuntu 24+ 生产服务器的纯部署初始化脚本合集（不做线上编译与开发环境），为后续静态前端一键命令生成器提供统一无交互入口。

## 架构与目录约定

- `basic/`：统一规范的单组件安装入口与历史兼容薄包装（保持路径稳定，避免破坏外部 GitHub Raw 直链）。
- `tests/`：所有安装脚本的隔离命令模拟测试，不修改宿主机、不执行真实安装。
- `docs/`：现行架构与维护文档；`docs/plans/` 存放阶段方案；`docs/archive/` 存放归档旧档。
- `oneclick/`、`preHeat/`、`scp/`：既有组合入口与已归档专用目录，原样保留不破坏旧引用。

## 脚本矩阵（纯服务器部署）

| 分区 | 脚本 | 来源与版本策略 | 参数 / 交互方式 |
|---|---|---|---|
| 基建网络 | `basic/tools.sh`（+ `curl-mtr-dig.sh` 薄包装） | 发行版官方 APT 源装排障工具，不锁 SSH、不升级全系统 | 无参数 |
| 基建网络 | `basic/bbr.sh`（+ `BBRv3.sh` 薄包装） | XanMod 官方 HTTPS APT 源，写 `/etc/sysctl.d/99-shtools-bbr.conf`，默认不自动重启 | 可选 `--reboot` |
| 容器网关 | `basic/docker.sh`（+ `docker-compose.sh` 薄包装） | Docker 官方 stable 源，动态最新稳定版 | 无参数 |
| 容器网关 | `basic/caddy.sh` | Caddy 官方 stable 源，最新稳定 Caddy 2，不做全系统 upgrade | 无参数 |
| 主力数据库 | `basic/pg.sh`（+ `PG17.sh` / `PG18.sh` 薄包装） | PGDG 官方源，`17` / `18` / `19`，固定大版本追最新补丁 | 位置参数 / `--version` / `PG_VERSION` / TTY 菜单 |
| 主力缓存 | `basic/redis.sh` | `packages.redis.io/deb` 官方源，动态最新稳定版 | 无参数 |
| 扩展数据库 | `basic/mongo.sh`（+ `mongoDB.sh` 薄包装） | MongoDB 官方源，`8.0`（默认 LTS）/ `7.0` | 位置参数 / `--version` / `MONGO_VERSION` / TTY 菜单 |
| 扩展数据库 | `basic/mysql.sh` | Oracle 官方 `repo.mysql.com`，`8.4`（默认 LTS）/ `innovation`，全无交互 | 位置参数 / `--version` / `MYSQL_VERSION` / TTY 菜单 |
| 扩展数据库 | `basic/couchbase.sh` | Couchbase 官方源社区版 `couchbase-server-community`，`8.0`（默认）/ `7.6` | 位置参数 / `--version` / `COUCHBASE_VERSION` / TTY 菜单 |
| 按需运行时 | `basic/python.sh` | Astral uv 预编译最新稳定 CPython | 无参数 |
