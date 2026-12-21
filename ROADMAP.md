# shtools ROADMAP

> 本项目进度快照源；同一事项只留一个当前状态，历史「下一步」不构成授权。

## 当前阶段

全部 13 个 Debian 13+ / Ubuntu 24+ 生产部署脚本与人机双模纯静态站（https://shtools.bbdao.vip）已完成双系统真机验收、彻底去交互化、零残留清理及 Cloudflare Workers Static Assets 正式上线，进入日常维护与按需扩展阶段。

## 进行中

- 无

## 待办

- 按需补充 UFW + Fail2ban 安全加固脚本（`basic/firewall.sh`）。

## 阻塞与待确认

- 无

## 最近完成

- 2026-12-21 18:18：`basic/go.sh` 在临时配置目录预置 Go 遥测 `mode=off`（等同 `go telemetry off`），修复 `go` 遥测计数与异步子进程在 `/root/.config` 或已删除的 `/tmp/tmp.*` 下留下文件的问题；`tests/go-install.py` 增加遥测关闭断言。
- 2026-12-21 18:01：修复 Ubuntu 26.04 新加坡实测 3 个问题 -- `basic/go.sh` 下载 Go 改为优先 IPv4、失败再走默认线路（规避 dl.google.com IPv6 对 `/go/` 返回 404）；`bbr`、`caddy`、`couchbase`、`docker`、`mongo`、`mysql`、`redis` 7 个脚本的 `sourceparts=-` / `preferencesparts=-` 改为临时空目录，消除 `/etc/apt/-/ DirectoryExists` 告警；上述 7 个脚本与 `pg.sh` 的 `apt-get download` 改在 `_apt` 所属子目录执行，消除 unsandboxed 告警；同步更新对应隔离模拟测试。
- 2026-12-19 22:57：完成 9 个脚本「同版本跳过下载」、`caddy.sh` / `go.sh` / `bbr.sh` 冲突检测与提示、全部 5 个带参数脚本彻底去交互化（统一默认最新稳定大版本）及 12 个装包脚本 `apt-get clean` 零残留清理；新增 `web/manifest.json`、`scripts/build-site.py`、`wrangler.jsonc` 落地人机双模纯静态站并上线至 `https://shtools.bbdao.vip`；升级前端 AI Agent 接入提示词、新增 Apache-2.0（`LICENSE` / `NOTICE`）并大版本重写 `README.md`。
- 2026-12-18 19:43：新增 `basic/go.sh`（通过 `go.dev/dl/?mode=json` 动态获取最新稳定版 Go，校验官方 SHA256 并安装到 `/usr/local/go`，已是最新稳定版自动跳过、高于候选不降级）及 `tests/go-install.py`；同步接入 `web/index.html` 与根文档。
- 2026-12-18 17:33：新增 `basic/mirror.sh`（默认切回 Debian / Ubuntu 官方原版源，可选清华／中科大／阿里云／腾讯云，兼容 DEB822 与 Ubuntu ARM64 `ubuntu-ports`，备份且失败自动回滚）及 `tests/mirror-install.py`；升级 `basic/bbr.sh` 适配 XanMod 最新包映射（`x64v4 -> x64v3`、`x64v1 -> lts`）、`basic/mysql.sh` 默认通道改为最新 `innovation`、`basic/tools.sh` 与 `basic/utils.sh` 支持按需传参单选工具；完成 OKTT 光学风格单页命令生成器 `web/index.html`（双 Tab、默认勾选官方源、国内源提示、12 个子工具实战命令 Tooltip）。
- 2026-12-18 15:50：拆分基础工具包 -- `basic/tools.sh` 瘦身聚焦 CDN 与网络链路诊断（`curl`、`wget`、`mtr-tiny`、`dnsutils`、`openssl`、`whois`、`netcat-openbsd`、`tcpdump`、`jq`，移除监控与下载器冗余），新增 `basic/utils.sh` 独立提供 `unzip`、`rsync`、`sqlite3`，并同步更新前端 Demo `web/index.html`、`tests/tools-install.py`、`tests/utils-install.py` 及根文档。
- 2026-12-18 12:59：按纯服务器部署定位完成目录架构规范化（更新 `.gitignore`、新增 `docs/plans/2026-12-18-server-deploy-refactor.md`、按规范重排 `AGENTS.md` / `README.md` / `ROADMAP.md` / `wget.txt`）；去掉 `basic/caddy.sh` 的全系统 `upgrade`；新增 `basic/tools.sh`、`basic/bbr.sh`、`basic/mongo.sh`、`basic/mysql.sh`、`basic/couchbase.sh` 并将 `curl-mtr-dig.sh`、`BBRv3.sh`、`mongoDB.sh` 改为薄包装入口，配齐全部隔离模拟测试。
- 2026-12-18 12:40：同步更新 `AGENTS.md`、`README.md`、`wget.txt`，标注 `preHeat/`（PreHeat）与 `scp/`（SuperCachePrep）已于 2026-12-18 正式归档，演进平台为 `WarmFleet`（既有脚本原样保留留档）。
- 2026-12-18 11:49：新增 `basic/redis.sh` 与 `tests/redis-install.py`，使用 `packages.redis.io/deb` 官方签名源动态安装最新稳定版，保持默认本机监听并验证服务与 `redis-cli ping`。
- 2026-12-18 11:41：合并 PostgreSQL 安装逻辑到 `basic/pg.sh`（支持 17/18/19，参数/`PG_VERSION`/交互菜单），将 `PG17.sh`、`PG18.sh` 改为薄包装入口并更新 `tests/pg-install.py`。
- 2026-11-20 16:34：统一 Docker 官方稳定源安装入口 `basic/docker.sh` 与 `basic/docker-compose.sh` 薄包装，验证成功后默认创建权限 `600` 的空 `/root/docker-compose.yml`。
- 2026-09-29 14:40：新增 `basic/python.sh`，通过 Astral uv 获取最新预编译 CPython 并设置 `/usr/local/bin` 默认命令。

## 最近验证

- 2026-12-21 18:18：Linode 新加坡 2（`sg-sin-2`）Debian 13 真机验收通过（该机 dl.google.com IPv6 对 `/go/` 同样 404）：从线上 `shtools.bbdao.vip` 拉取的 `tools`、`utils`、`caddy`、`pg 19`、`redis`、`go` 首次安装与二次重跑均成功且全部跳过下载，日志无 `W:` / unsandboxed 告警；nftables 屏蔽 IPv4 443 时 `go.sh` 正确切换默认线路并报错退出；遥测修复版 `go.sh` 全新安装与重跑后等待 25 秒 `/root`、`/tmp` 均无残留；`python3 tests/go-install.py` 25 场景通过。未在真实纯 IPv6 机器上实测，临时测试机已销毁。
- 2026-12-21 18:01：Linode 新加坡 2（`sg-sin-2`）Ubuntu 26.04.1 真机验收通过（该机 dl.google.com IPv6 对 `/go/` 实测 404）：`tools`、`utils`、`caddy`、`pg 19`、`redis`、`go` 首次安装与二次重跑均成功且全部跳过下载，日志无 `W:` / unsandboxed 告警，/root 无残留；iptables 屏蔽 IPv4 443 时 `go.sh` 正确切换默认线路并在两线均失败时报错退出。`bash -n basic/*.sh`、`git diff --check`、9 套相关隔离模拟测试与 `scripts/build-site.py` 构建通过；未在 Debian 13 与真实纯 IPv6 机器上实测，临时测试机已销毁。
- 2026-12-19 22:57：完成 Linode 双系统（Debian 13 `trixie` + Ubuntu 24.04 `noble`）全量真机 E2E 验收（10 个脚本首次安装与二次重跑跳过下载、4 项冲突检测与提示全部通过，临时测试机已销毁归零）；全量 `bash -n basic/*.sh`、13 套隔离模拟测试、`scripts/build-site.py` 静态站点构建、前端渲染视觉自检及 `https://shtools.bbdao.vip` 线上 4 入口与 AI Bot UA 抓取均验证通过。
- 2026-12-18 19:43：`bash -n basic/go.sh`、`git diff --check` 及 `python3 tests/go-install.py` 的 23 个隔离模拟场景通过（涵盖 amd64/arm64、已是最新跳过、旧版升级、禁止降级、SHA256 校验失败、预发行拒绝、二进制版本不匹配等）；未进行 Linux 实机安装。
- 2026-12-18 17:33：`bash -n basic/*.sh`、`git diff --check`、`tests/mirror-install.py`（26 场景）、`tests/tools-install.py`（23 场景）、`tests/utils-install.py`（15 场景）、`tests/bbr-install.py`（42 场景）、`tests/mysql-install.py`（56 场景）全部通过；`web/index.html` 多轮实机截图视觉验收通过。未进行 Linux 实机安装。
- 2026-12-18 15:50：`bash -n basic/tools.sh basic/utils.sh`、`git diff --check`、`python3 tests/tools-install.py`（22 场景）与 `python3 tests/utils-install.py`（14 场景）全部通过；`web/index.html` 渲染截图视觉验收通过。未进行 Linux 实机安装。
- 2026-12-18 13:02：全量脚本语法 `bash -n basic/*.sh`、`git diff --check`、`tests/caddy-candidate.sh` 回归以及 5 套新增／重构模拟测试共 257 个场景全部通过（`tools` 22、`bbr` 41、`mongo` 87、`mysql` 56、`couchbase` 51）；未进行 Linux 实机安装。
- 2026-12-18 11:49：`bash -n basic/redis.sh`、`git diff --check` 及 `python3 tests/redis-install.py` 的 38 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-12-18 11:41：`bash -n basic/pg.sh basic/PG17.sh basic/PG18.sh`、`git diff --check` 及 `python3 tests/pg-install.py` 的 70 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-11-20 16:34：Docker 两个脚本 `bash -n` 与 `python3 tests/docker-install.py` 的 45 个隔离模拟场景通过。未进行 Linux 实机安装。
- 2026-09-29 14:40：`bash -n basic/python.sh` 与 `python3 tests/python-install.py` 的 15 个隔离模拟场景通过。未进行 Linux 实机安装。
