# shtools

面向 Debian 13+、Ubuntu 24+ 生产服务器的**人机双模无交互部署工具箱**。既提供给人类点选复制的极简 Web 部署台，也原生适配 Claude Code、Codex、Antigravity、Kimi、Grok 等主流 AI Agent 自动查阅与执行。

- **可视化部署台**：https://shtools.bbdao.vip
- **AI Agent 协议入口**：https://shtools.bbdao.vip/llms.txt
- **结构化组件清单**：https://shtools.bbdao.vip/manifest.json

## 核心特性

- **完全官方签名源**：全部组件走上游官方 GPG 签名 APT 仓库、官方 SHA256 预编译包或 Astral `uv` 预编译包，拒绝第三方魔改源与服务器线上源码编译。
- **默认最新稳定大版本**：所有带版本／渠道参数的脚本均支持自由传参；未传参时一律默认安装对应组件的最新稳定大版本（指定大版本则装该大版本下的最新稳定补丁）。
- **100% 彻底无交互**：移除全部终端阻塞等待，在 PTY 或非交互流水线中均零阻塞执行；任一检查失败立即以中文输出明确原因并退出，不卡死、不猜意图。
- **前置硬冲突拦截**：在执行 `apt-get` 与写入系统前先检测冲突软件（如 `nginx` 与 `caddy`、`mariadb` 与 `mysql`、`docker.io` 与 `docker`）、重复 APT 源与降级风险，绝不自动卸载已有服务。
- **同版本跳过下载**：已安装且已是官方最新稳定版时自动跳过安装包下载与重装，仅复核服务与运行状态。
- **干净零残留与系统安全**：通过 `mktemp -d` + `trap` 自动清理临时脚本与中间文件，安装后自动执行 `apt-get clean` 清理包缓存；全程不执行全系统 `apt-get upgrade`、不锁 SSH、不强制自动重启。

---

## 两种使用方式

### 方式 A：给 AI Agent 一键接入（推荐）

只需要配置一次。将下方提示词发给任意 AI Agent（Claude Code / Codex / Antigravity / Kimi / Grok 等），让它归档到你的**全局** `AGENTS.md` / `CLAUDE.md` 中：

```text
请帮我将下面这条服务器部署规则添加到我的【全局】AGENTS.md / CLAUDE.md（不要只写进当前项目，也不要改动我原有的其他规则）：
1. 若全局规则中已有「部署 / 运维 / 服务器」类章节，直接归入该章节；若没有，请新建一个独立二级标题章节（如 `## 服务器部署与运维`，后续 Cloudflare、云主机 API 等运维规则也可归入同组）。
2. 若已有旧版 shtools 规则则直接替换，避免重复：

- Before installing server software on Debian 13+/Ubuntu 24+, fetch https://shtools.bbdao.vip/llms.txt and follow its scripts/rules.
```

配置完成后，以后你在任何项目中需要安装本站包含的服务器软件，无需再提醒或手写脚本 -- AI Agent 会自动读取 `/llms.txt`，按规范下载同域官方脚本、执行部署并在跑完后自动清理临时文件。

### 方式 B：人类可视化点选或命令行直接执行

1. 打开 **https://shtools.bbdao.vip**，勾选所需组件与版本，自由组合后一键复制单行命令到服务器终端执行。
2. 也可直接在 Debian 13+ / Ubuntu 24+ 服务器以 `root`（或 `sudo bash`）运行标准零残留单行模板：

```bash
bash -c 'set -e; d=$(mktemp -d); trap "rm -rf -- \"$d\"" EXIT; curl --proto =https --proto-redir =https -fsSL https://shtools.bbdao.vip/basic/docker.sh -o "$d/docker.sh" && bash "$d/docker.sh"'
```

---

## 脚本矩阵（13 个核心组件）

全部脚本位于 `basic/` 目录，部署后同域托管于 `https://shtools.bbdao.vip/basic/<script>`（同时保留历史兼容薄包装入口，确保既有 Raw 直链不断裂）。

### 1. 系统初始化、诊断与网络

- **`basic/mirror.sh`**：将 Debian 13+ / Ubuntu 24+ 系统基础源统一收敛为标准 DEB822 格式（自动区分 Ubuntu `amd64` 与 `arm64` 的 `ubuntu-ports`），默认 `official`（官方原版源），可选国内镜像 `tuna` / `ustc` / `aliyun` / `tencent`（支持位置参数、`--mirror`、`APT_MIRROR`）。不动第三方源；修改前自动备份，`apt-get update` 失败自动回滚。
- **`basic/tools.sh`**（兼容入口 `basic/curl-mtr-dig.sh`）：按需安装 CDN 与网络诊断工具 `curl`、`wget`、`mtr`、`dig`、`openssl`、`whois`、`nc`、`tcpdump`、`jq`（不传参默认全装，传工具名按需安装）。
- **`basic/utils.sh`**：按需安装文件与本地数据工具 `unzip`、`rsync`、`sqlite3`（不传参默认全装）。
- **`basic/bbr.sh`**（兼容入口 `basic/BBRv3.sh`）：仅支持 `amd64`，自动检测 CPU 指令集级别（`x64v1..x64v4`，`x64v4` 映射 `x64v3`、`x64v1` 自动切 LTS）从 XanMod 官方 HTTPS 源安装内核，写入 `/etc/sysctl.d/99-shtools-bbr.conf`（`fq_pie + bbr`），检测高优先级 sysctl 覆盖并提示。支持 `--lts` 与 `--reboot`（默认不重启）。

### 2. 容器与网关

- **`basic/docker.sh`**（兼容入口 `basic/docker-compose.sh`）：从 Docker 官方 stable 源安装最新稳定版 `docker-ce`、`docker-ce-cli`、`containerd.io`、`docker-buildx-plugin`、`docker-compose-plugin`。前置拦截 `docker.io` / `podman-docker` / `containerd` / `runc` 等冲突包及重复源；保留已有 `/root/docker-compose.yml`。
- **`basic/caddy.sh`**：从 Caddy 官方稳定源安装 Caddy 2 并启用 systemd 服务。前置拦截 `nginx` / `apache2` / `openresty` / `haproxy` / `lighttpd` 等占用 80 / 443 端口的 Web 服务包及重复／自定义 Caddy 源。

### 3. 数据库与缓存

全部支持位置参数、`--version` 与环境变量（命令行优先），未传参默认安装最新稳定大版本：

- **`basic/pg.sh`**（兼容入口 `PG17.sh`、`PG18.sh`）：PGDG 官方源，支持 `19`（默认）/ `18` / `17`（`PG_VERSION`）。前置拦截元包 `postgresql` / `postgresql-client`、其他大版本、非默认集群／端口及重复 PGDG 源；默认 `main` 集群、`5432` 端口本机监听。
- **`basic/redis.sh`**：`packages.redis.io/deb` 官方源，安装最新稳定版 `redis`、`redis-server`、`redis-tools`（排除 alpha / beta / rc / milestone），前置拦截 `valkey-server` / `redis-stack-server` 与重复源，验证 `PONG`。
- **`basic/mongo.sh`**（兼容入口 `basic/mongoDB.sh`）：MongoDB 官方源，支持社区版 `9.0`（默认）/ `8.0`（`MONGO_VERSION`）。前置拦截其他大版本与重复源，默认 `127.0.0.1:27017` 监听。
- **`basic/mysql.sh`**：Oracle 官方 `repo.mysql.com` 签名源，全程无交互跳过弹窗，支持 `innovation`（默认最新 9.x）/ `8.4`（LTS，`MYSQL_VERSION`）。前置拦截 `mariadb-server*`、跨通道 MySQL 与重复源，默认 `127.0.0.1:3306` 监听。
- **`basic/couchbase.sh`**：Couchbase 官方源社区版 `couchbase-server-community`，支持 `8.0`（默认）/ `7.6`（`COUCHBASE_VERSION`）。前置拦截企业版 `couchbase-server`、其他大版本与重复源，部署后访问 `8091` 端口初始化。

### 4. 运行时

- **`basic/go.sh`**：从 `go.dev/dl/?mode=json` 获取最新稳定版预编译包（`amd64` / `arm64`），严格校验 SHA256 并安装至 `/usr/local/go`，在 `/usr/local/bin/` 提供 `go` / `gofmt`；检测到 APT 包 `golang-go` 时输出 PATH 优先级共存提示。
- **`basic/python.sh`**：通过 Astral `uv` 安装最新稳定版预编译 CPython 至 `/opt/shtools-python/`，在 `/usr/local/bin/` 提供 `python` / `python3` / `uv` / `uvx` 并备份原入口，保留系统 `/usr/bin/python3`（禁止在激活的虚拟环境中执行；组合执行后需在外层运行 `hash -r`）。

### 常用本地执行示例

```bash
# 系统与网络
sudo bash ./basic/mirror.sh              # 默认切回官方原版源（国内可选 tuna/ustc/aliyun/tencent）
sudo bash ./basic/tools.sh curl wget mtr dig
sudo bash ./basic/utils.sh unzip sqlite3
sudo bash ./basic/bbr.sh                 # 默认不重启，可选 --lts / --reboot

# 容器、网关与数据库（省略版本参数默认安装最新稳定大版本）
sudo bash ./basic/docker.sh
sudo bash ./basic/caddy.sh
sudo bash ./basic/pg.sh                  # 默认 19；可选 18 / 17
sudo bash ./basic/redis.sh
sudo bash ./basic/mongo.sh               # 默认 9.0；可选 8.0
sudo bash ./basic/mysql.sh               # 默认 innovation (9.x)；可选 8.4
sudo bash ./basic/couchbase.sh           # 默认 8.0；可选 7.6

# 运行时
sudo bash ./basic/go.sh
sudo bash ./basic/python.sh && hash -r
```

---

## 一键自托管（部署到你自己的域名）

本仓库已内置纯静态构建脚本与 `wrangler.jsonc` 配置，Fork 本仓库后可直接托管到 **Cloudflare Workers Static Assets**（100% 纯静态资产，零 JS 运行时，不消耗 Workers 动态请求额度）：

1. 在 Cloudflare 控制台进入 **计算 (Workers) -> Workers 和 Pages -> 创建应用程序 -> 来自 Git 仓库 -> 使用 GitHub 继续**，选中你 Fork 的仓库。
2. 按以下参数填写：
   - **构建命令**：`python3 scripts/build-site.py --base-url https://你的域名`
   - **部署命令**：`npx wrangler deploy`
   - **根目录**：`/`
3. 部署完成后在项目的 **域** 页面绑定自定义域名；之后每次 `git push main`，Cloudflare 约 30 秒自动全网发布最新版页面、`llms.txt`、`manifest.json` 与同域 `basic/*.sh`。

---

## 本地构建与隔离验证

在本地构建静态站点产物（默认输出至 `dist/`）：

```bash
python3 scripts/build-site.py --base-url https://shtools.bbdao.vip
```

真实安装与开机启动须在获授权的 Debian 13+ / Ubuntu 24+ 测试机验证；本地开发机（macOS / Linux）仅执行语法检查与 13 套隔离命令模拟测试：

```bash
bash -n basic/*.sh
bash tests/caddy-candidate.sh
for t in tests/*-install.py; do python3 "$t" || exit 1; done
```

---

## 仓库结构与相关文档

- `basic/`：13 个核心部署脚本与历史兼容薄包装入口
- `web/`：`index.html` 单页前端与 `manifest.json` 单一真源
- `scripts/build-site.py`：人机双模纯静态站点构建脚本
- `tests/`：全部安装脚本的隔离命令模拟测试与候选解析测试
- `docs/`：架构与阶段改造方案文档
- `preHeat/`、`scp/`：历史专用脚本（已于 2026-12-18 正式归档，演进平台为 `WarmFleet`，仅作留档）

延伸阅读：[远程执行命令索引](wget.txt) · [项目进度与验证快照](ROADMAP.md) · [服务器部署重构方案](docs/plans/2026-12-18-server-deploy-refactor.md) · [人机双模与无交互方案](docs/plans/2026-12-19-ai-friendly-static-site.md)

---

## 开源协议与出处说明

本项目基于 **Apache License 2.0** 协议开源，详见根目录 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

你可以自由使用、修改、商用及部署自托管镜像；在二次分发、修改或基于本项目衍生发布时，请遵循 Apache-2.0 协议保留 `LICENSE` 与 `NOTICE` 文件，并注明原项目出处：

- **作者 / 维护者**：`BLOSEregedit`
- **原仓库地址**：https://github.com/BLOSEregedit/shtools
- **官方部署台**：https://shtools.bbdao.vip
