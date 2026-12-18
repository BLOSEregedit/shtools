#!/usr/bin/env bash
# 保留原入口；安装逻辑统一在 bbr.sh，默认不自动重启。
set -Eeuo pipefail
if [[ $# -eq 1 && ( $1 == -h || $1 == --help ) ]]; then
    printf '用法：sudo bash ./BBRv3.sh [--reboot]（薄包装入口，拉取并执行 basic/bbr.sh，默认不自动重启）\n'
    exit 0
fi
[[ $(uname -s) == Linux && $EUID -eq 0 ]] \
    || { printf '错误：请在 Linux 上以 root 或 sudo bash 执行。\n' >&2; exit 1; }

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
url=https://raw.githubusercontent.com/BLOSEregedit/shtools/main/basic/bbr.sh
if command -v curl >/dev/null; then
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
        "$url" -o "$scratch/bbr.sh"
elif command -v wget >/dev/null; then
    wget --https-only --timeout=30 --tries=3 -O "$scratch/bbr.sh" "$url"
else
    printf '错误：需要 curl 或 wget 下载安装脚本。\n' >&2
    exit 1
fi
if [[ $# -gt 0 ]]; then
    bash "$scratch/bbr.sh" "$@"
else
    bash "$scratch/bbr.sh"
fi
