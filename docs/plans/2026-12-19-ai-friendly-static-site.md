# shtools 人机双模静态站与 AI-First 无交互改造方案

- 状态：已实施（待绑定 Cloudflare Pages 自定义域名上线）
- 日期：2026-12-19
- 适用范围：前端站点（`web/`）、公开脚本分发（`basic/`）、全部 13 个 Debian 13+ / Ubuntu 24+ 部署脚本

## 1. 背景与目标

`shtools` 已有面向人类访客的单页命令生成器（`web/index.html`）与 13 个经 Linode 双系统真机验收的部署脚本。随着团队高频使用多种主流 AI Agent（Claude Code、Codex、Antigravity、Kimi、Grok 等）开展多项目开发，需要让站点从「只给人点选复制」升级为「人机双模纯静态站」：

1. **服务全团队与公开访客**：任何 AI Agent 访问同一个公开域名，即可直接读取可用脚本清单、参数约定与冲突规则，直接调用现成脚本部署，无需再自行查阅官网或临时手写安装脚本。
2. **零后端与极速更新**：基于 GitHub 开源仓库 + Cloudflare Pages 自动构建发布，每次 `git push` 自动全网生效，免费无限静态流量、无需维护服务器。
3. **AI-First 彻底无交互**：面向 AI Agent 自动执行场景，所有脚本严禁任何阻塞式人工交互；宁可明确报错退出并由 AI 汇总失败原因，也绝不卡在终端等待用户输入。

## 2. 托管与发布架构

### 首选主站：GitHub + Cloudflare Pages + 自定义域名

- **真源**：GitHub 开源仓库（`main` 分支）。
- **发布**：Cloudflare Pages 绑定仓库，`git push main` 后约 30 秒自动发布至全球边缘节点，自带免费 HTTPS、历史版本回滚与无限静态流量。
- **流量适配**：整站纯文本资产不足 100 KB；90%+ 的海外 AI Agent 请求与海外生产机走 Cloudflare 全球边缘节点极稳；国内人类访客加载纯静态页同样快速，且无需 ICP / 公安备案、无带宽打满与账单风险。
- **上线前必检项**：在 Cloudflare 域名设置中关闭 **AI Bots 拦截（Block AI Bots）** 与 **Bot Fight Mode**，确保 `/llms.txt`、`/manifest.json`、`/basic/*` 对 Claude / Codex / AGY / Kimi / Grok 等全部抓取请求完全放行。

### 备选资源定位（首期不接入主站）

- **国内上海云服务器**：首期不挂主站域名（避免 ICP 备案、小带宽与海外回源慢问题）；仅在未来若出现国内无代理生产机 `curl` 频繁超时时，按需作为只读镜像子域名（如 `cn.<domain>`）接入。
- **Akamai / Linode**：用于按需创建临时 Debian 13 / Ubuntu 24.04 测试机做真机 E2E 回归验证；未来若扩展大体积私有包或企业级分发再考虑 Akamai CDN / Object Storage。

## 3. 人机双模静态站设计

同一自定义域名下以纯静态文件提供 4 层递进入口：

### 3.1 `/manifest.json`（单一真源）

使用标准 JSON 维护全部 13 个组件的元数据，避免人类页面与 AI 文档漂移：

- 全局字段：`version`、`os_requirements`（Debian 13+ / Ubuntu 24+、root、systemd）、`non_interactive: true`、`base_url`
- 组件字段：`id`、`name`、`group`、`script_path`（如 `/basic/pg.sh`）、`args_schema`、`default_args`、`conflicts`、`idempotent`、`requires_reboot`、`verify_cmd`

### 3.2 `/llms.txt`（全平台 AI Agent 通用入口）

- 控制在 2--3 KB 纯 Markdown，极省 Token，所有支持读网页或 `curl` 的 Agent（含网页版 Kimi / Grok）均可直接消费。
- 内容结构：
  1. 系统前提与安全红线（Debian 13+ / Ubuntu 24+、root、systemd、绝不自动卸载冲突软件、禁止全系统 `apt-get upgrade`）。
  2. 全部 13 个组件的同域直链、参数选项、默认版本与冲突说明。
  3. 组合执行标准模板（多脚本用子 shell 包裹、外层 `hash -r`）。
  4. **AI 执行约定**：仅执行清单内脚本，不自行编造未列出的参数；遇前置冲突报错或非 0 退出码时立即停止，直接向用户汇报「因 xxx 原因，xxx 未部署成功」，禁止自行强行卸载旧服务。

### 3.3 `/`（`web/index.html`）与同域脚本（`/basic/*.sh`）

- 将 `basic/*.sh` 随静态站点同域发布，减少对 `raw.githubusercontent.com` 的外部依赖与限流风险。
- `web/index.html` 默认通过 `location.origin` 动态拼接当前域名下的 `/basic/*.sh`（本地 `file://` 打开时自动回退 GitHub Raw）。
- 纯静态零额度设计：不启用 Cloudflare Pages Functions / Workers（彻底零请求额度消耗与账单风险）；在 `web/index.html` 的 `<head>` 中提供 `<link rel="alternate" type="text/markdown" href="/llms.txt">` 静态发现标签，并内置「已原生适配 AI Agent」卡片一键复制中文引导词 + 极简 20-token 英文路由句写入全局 `AGENTS.md`，无需单独维护 Skill。

## 4. AI-First 彻底无交互规范（下一步脚本改造）

### 问题背景

AI Agent（尤其是带 PTY 的 CLI Agent）执行脚本时，`[[ -t 0 ]]` 可能为真。当前仍有 5 个脚本在检测到交互终端时会通过 `read -r` 等待用户输入，存在卡死超时的风险：

- `basic/pg.sh`（交互提示选 17 / 18 / 19）
- `basic/mongo.sh`（交互提示选 9.0 / 8.0）
- `basic/mysql.sh`（交互提示选 innovation / 8.4）
- `basic/couchbase.sh`（交互提示选 8.0 / 7.6）
- `basic/mirror.sh`（交互提示选 official / tuna / ustc / aliyun / tencent）

### 统一改造原则

1. **移除全部 `read -r` 交互分支**：无论是否处于 TTY 终端，脚本一律非交互执行，绝不等待键盘输入。
2. **明确参数与默认策略**：
   - 所有带版本／渠道参数的脚本均默认采用**最新大版本的稳定版**（`pg.sh` 默认 `19`、`mongo.sh` 默认 `9.0`、`mysql.sh` 默认 `innovation`、`couchbase.sh` 默认 `8.0`、`mirror.sh` 默认 `official`），未传参时直接执行，绝不阻塞询问。
3. **底层工具全链路非交互**：保持 `DEBIAN_FRONTEND=noninteractive`、`NEEDRESTART_MODE=a`、`--force-confdef`、`--force-confold`、`psql -P pager=off` 等设置，确保任何子进程都不弹 TUI 或翻页器。
4. **失败即停、原因清晰**：遇到系统版本不符、缺少权限、端口／包冲突、重复源、无稳定候选或降级风险时，立即以中文输出明确根因并以非 0 退出，便于 AI Agent 直接转述给用户。

## 5. 实施步骤建议

1. **脚本去交互改造**：移除上述 5 个脚本的 `[[ -t 0 ]]` + `read -r` 交互分支，同步更新对应 `tests/*-install.py` 与 `README.md` 用法说明。
2. **构建单一真源与双模产物**：新增 `web/manifest.json` 与 `scripts/build-site.py`，产出 `dist/` 发布目录（包含 `index.html`、`manifest.json`、`llms.txt`、`_headers`、`basic/*.sh`）。
3. **上线与验证**：绑定 Cloudflare Pages 与自定义域名，关闭 AI Bots 拦截，使用 `curl` 与多家 AI Agent 实测抓取 `/llms.txt` 并执行部署命令。
