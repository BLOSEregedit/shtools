#!/usr/bin/env python3
"""构建 shtools 人机双模静态站（供 Cloudflare Pages 或任意静态托管直接发布）。

默认输出到 dist/，包含：
- index.html        人类可视化命令生成器
- manifest.json     机器可读单一真源
- llms.txt          全平台 AI Agent 通用入口（Claude / Codex / AGY / Kimi / Grok 等）
- SKILL.md          团队共享 Agent Skill 文件
- basic/*.sh        全部同域部署脚本与历史兼容薄包装
- _headers          Cloudflare Pages 静态响应头配置
"""
import argparse
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / 'web' / 'manifest.json'
INDEX_PATH = ROOT / 'web' / 'index.html'
BASIC_DIR = ROOT / 'basic'
DEFAULT_OUT = ROOT / 'dist'


def render_llms_txt(manifest: dict, base_url: str) -> str:
    base = base_url.rstrip('/')
    script_prefix = f'{base}/basic' if base else '/basic'
    manifest_url = f'{base}/manifest.json' if base else '/manifest.json'
    skill_url = f'{base}/SKILL.md' if base else '/SKILL.md'

    lines = [
        '# shtools -- Debian 13+ / Ubuntu 24+ 生产服务器无交互部署脚本',
        '',
        f'> {manifest["description"]}',
        f'> 结构化清单：{manifest_url} | Agent Skill：{skill_url} | 源码仓库：{manifest["repository"]}',
        '',
        '## 适用环境与硬性前提',
        '',
        '- 系统：Debian 13+ 或 Ubuntu 24.04+（仅 Linux）',
        '- 权限：必须以 `root` 或 `sudo bash` 执行',
        '- 服务管理：服务类组件要求运行 `systemd`',
        '- 执行特性：全部脚本 **100% 无交互**（无 `read` 阻塞）、不执行全系统 `apt-get upgrade`、已安装官方最新稳定版时自动跳过下载',
        '',
        '## AI Agent 执行红线（必读）',
        '',
    ]
    for rule in manifest['ai_rules']:
        lines.append(f'- {rule}')

    lines.extend([
        '',
        '## 可用组件清单（按推荐执行顺序）',
        '',
    ])
    for comp in sorted(manifest['components'], key=lambda item: item['order']):
        url = f'{script_prefix}/{comp["script"]}'
        default_str = ' '.join(comp['default_args']) if comp['default_args'] else '无（默认最新稳定版）'
        opts_str = ', '.join(comp['options']) if comp['options'] else '无参数'
        extra = []
        if comp.get('requires_reboot'):
            extra.append('需重启生效，默认不自动重启')
        if comp.get('post_hook'):
            extra.append(f'执行后运行 `{comp["post_hook"]}`')
        extra_str = f'；{"；".join(extra)}' if extra else ''
        lines.append(
            f'- **{comp["id"]}** (`{url}`): {comp["summary"]} '
            f'可选参数：`{opts_str}`；默认：`{default_str}`；冲突说明：{comp["conflicts"]}{extra_str}'
        )

    lines.extend([
        '',
        '## 标准执行模板',
        '',
        '单个组件（以 PostgreSQL 默认最新稳定版 19 为例）：',
        '',
        '```bash',
        f"bash -c 'set -e; d=$(mktemp -d); trap \"rm -rf -- \\\"$d\\\"\" EXIT; "
        f"curl --proto =https --proto-redir =https -fsSL {script_prefix}/pg.sh -o \"$d/pg.sh\" && bash \"$d/pg.sh\" 19'",
        '```',
        '',
        '多组件组合（按上表 order 顺序依次下载并执行；若含 `python.sh`，最外层追加 `&& hash -r`）：',
        '',
        '```bash',
        '(',
        'set -euo pipefail',
        'd=$(mktemp -d)',
        'trap \'rm -rf -- "$d"\' EXIT',
        f'curl --proto =https --proto-redir =https -fsSL {script_prefix}/docker.sh -o "$d/docker.sh" && bash "$d/docker.sh"',
        f'curl --proto =https --proto-redir =https -fsSL {script_prefix}/redis.sh -o "$d/redis.sh" && bash "$d/redis.sh"',
        ')',
        '```',
        '',
        '若目标域名网络异常，可将脚本前缀临时回退至 GitHub Raw：'
        f'`{manifest["fallback_script_base"]}`。',
        '',
    ])
    return '\n'.join(lines)


def render_skill_md(manifest: dict, base_url: str) -> str:
    base = base_url.rstrip('/')
    llms_url = f'{base}/llms.txt' if base else '/llms.txt'
    manifest_url = f'{base}/manifest.json' if base else '/manifest.json'
    script_prefix = f'{base}/basic' if base else '/basic'

    lines = [
        '---',
        'name: shtools-server-deploy',
        'description: 在 Debian 13+ / Ubuntu 24+ 生产服务器上部署基础软件（Docker、Caddy、PostgreSQL、Redis、MongoDB、MySQL、Couchbase、Go、Python+uv、BBRv3、系统换源与网络工具）时优先使用本技能。',
        '---',
        '',
        '# shtools 服务器无交互部署技能',
        '',
        '## 使用流程',
        '',
        f'1. 在编写任何安装命令前，先读取 `{llms_url}`（或结构化清单 `{manifest_url}`）确认可用组件与最新参数。',
        '2. 核对目标服务器满足 Debian 13+ / Ubuntu 24+、root（或 sudo）与 systemd 前提。',
        f'3. 直接从 `{script_prefix}/<script>` 下载并执行对应脚本；多个组件按 `manifest.json` 的 `order` 从小到大依次执行。',
        '4. 全部脚本为 100% 无交互执行，未指定版本时默认安装最新稳定大版本；已安装官方最新稳定版时自动跳过下载。',
        '5. 遇到冲突拦截或非 0 退出码时立即停止，原样向用户报告失败组件与具体原因，严禁自行卸载已有服务或覆盖已有软件源。',
        '',
    ]
    return '\n'.join(lines)


def render_headers() -> str:
    return '\n'.join([
        '/llms.txt',
        '  Content-Type: text/plain; charset=utf-8',
        '  Access-Control-Allow-Origin: *',
        '  Cache-Control: public, max-age=300',
        '',
        '/SKILL.md',
        '  Content-Type: text/markdown; charset=utf-8',
        '  Access-Control-Allow-Origin: *',
        '  Cache-Control: public, max-age=300',
        '',
        '/manifest.json',
        '  Content-Type: application/json; charset=utf-8',
        '  Access-Control-Allow-Origin: *',
        '  Cache-Control: public, max-age=300',
        '',
        '/basic/*',
        '  Content-Type: text/plain; charset=utf-8',
        '  Access-Control-Allow-Origin: *',
        '  Cache-Control: public, max-age=300',
        '',
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description='构建 shtools 人机双模静态站')
    parser.add_argument('--out', default=str(DEFAULT_OUT), help='输出目录（默认 dist）')
    parser.add_argument(
        '--base-url',
        default=os.environ.get('SITE_BASE_URL', os.environ.get('CF_PAGES_URL', '')),
        help='站点完整基址（例如 https://sh.example.com）；未设置时使用相对路径',
    )
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    out_dir = Path(args.out)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 校验清单中引用的每个脚本均真实存在
    for comp in manifest['components']:
        script_path = BASIC_DIR / comp['script']
        if not script_path.is_file():
            raise FileNotFoundError(f'清单引用脚本不存在：{script_path}')

    shutil.copy2(INDEX_PATH, out_dir / 'index.html')

    out_manifest = dict(manifest)
    if args.base_url:
        out_manifest['base_url'] = args.base_url.rstrip('/')
    (out_dir / 'manifest.json').write_text(
        json.dumps(out_manifest, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    (out_dir / 'llms.txt').write_text(render_llms_txt(manifest, args.base_url), encoding='utf-8')
    (out_dir / 'SKILL.md').write_text(render_skill_md(manifest, args.base_url), encoding='utf-8')
    (out_dir / '_headers').write_text(render_headers(), encoding='utf-8')

    basic_out = out_dir / 'basic'
    basic_out.mkdir(parents=True, exist_ok=True)
    for sh_file in sorted(BASIC_DIR.glob('*.sh')):
        shutil.copy2(sh_file, basic_out / sh_file.name)

    print(f'构建完成：{out_dir}（{len(manifest["components"])} 个组件，base_url={args.base_url or "relative"}）')


if __name__ == '__main__':
    main()
