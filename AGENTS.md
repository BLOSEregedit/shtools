# shtools 项目规范

## 项目定位与核心功能

面向 Debian 13+、Ubuntu 24+ 生产服务器的纯部署初始化脚本合集（Bash + 官方签名 APT 源 / 官方预编译包），不面向服务器线上编译或开发环境，为后续静态前端一键命令生成器提供统一无交互入口。

- 基建与网关：系统 APT 换源（`mirror.sh`）、CDN 网络诊断包（`tools.sh`）、文件与本地数据工具（`utils.sh`）、XanMod BBRv3（`bbr.sh`）、Docker + Compose（`docker.sh`）、Caddy 2（`caddy.sh`）。
- 数据库与运行时：PostgreSQL 17/18/19（`pg.sh`）、Redis（`redis.sh`）、MongoDB 8.0/7.0（`mongo.sh`）、MySQL 8.4/innovation（`mysql.sh`）、Couchbase 社区版 8.0/7.6（`couchbase.sh`）、Go（`go.sh`）、Python + uv（`python.sh`）。

## 核心目录结构

```text
shtools/
├── basic/       # 单组件安装主脚本与历史兼容薄包装入口
├── tests/       # 全部安装脚本的隔离命令模拟测试
├── docs/        # 现行架构与阶段方案文档（docs/plans/、docs/archive/）
├── oneclick/    # 既有组合入口脚本
├── preHeat/     # PreHeat 历史专用脚本（2026-12-18 已归档，演进平台 WarmFleet）
└── scp/         # SuperCachePrep 历史专用脚本（2026-12-18 已归档，演进平台 WarmFleet）
```

## 文档入口

- 项目说明与使用手册：`README.md`
- 远程执行命令索引：`wget.txt`
- 当前进度与验证快照：`ROADMAP.md`
- 重构与升级方案：`docs/plans/2026-12-18-server-deploy-refactor.md`

## 约定与注意事项

- 统一行为基线：先检查系统版本（Debian 13+ / Ubuntu 24+）、权限（root）、systemd 与冲突包／重复源，再修改服务器；所有新脚本均不执行全系统 `apt-get upgrade`、不锁 SSH、不强制自动重启。
- 官方源与版本策略：一律走组件官方签名 APT 源（Python 走 Astral uv 预编译包）和隔离官方索引校验候选版本，排除 alpha / beta / rc 等预发行版，拒绝自动降级；未来发行版须以官方仓库实际可用性为准。
- 统一入口与薄包装：`pg.sh`、`docker.sh`、`tools.sh`、`bbr.sh`、`mongo.sh` 维护核心逻辑，旧入口（`PG17.sh`、`PG18.sh`、`docker-compose.sh`、`curl-mtr-dig.sh`、`BBRv3.sh`、`mongoDB.sh`）保留为薄包装以兼容既有 GitHub Raw 直链。
- 多版本数据库参数规范：`pg.sh`、`mongo.sh`、`mysql.sh`、`couchbase.sh` 统一支持位置参数、`--version`、`*_VERSION` 环境变量（命令行优先）与交互终端菜单选择。
- 兼容性雷区：macOS 默认文件系统大小写不敏感且自带 Bash 3.2，禁止依赖 Bash 4+ 语法（如 `${var,,}`），测试脚本中所有非交互 `subprocess.run` 必须显式传入 `stdin=subprocess.DEVNULL` 与超时。

## 项目红线

- 本地开发与审查严禁执行真实安装；须使用 `bash -n` 和 `tests/` 隔离模拟验证，真实安装仅限获授权的 Linux 测试机。
- 修改单个组件脚本时不顺带改动无关脚本；不破坏 `basic/` 下已公开的历史薄包装 URL。
- 临时验证文件统一放 `.tmp/<task-slug>/`，不得入 Git。

## 常用命令与验证

日常局部改动（单组件语法 + 定向模拟测试）：

```bash
bash -n basic/<script>.sh && python3 tests/<script>-install.py
```

跨模块改动或发布前（全量语法 + 全量模拟测试）：

```bash
bash -n basic/*.sh
bash tests/caddy-candidate.sh
for t in tests/*-install.py; do python3 "$t" || exit 1; done
```
