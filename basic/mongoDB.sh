#!/usr/bin/env bash
# 保留原独立入口；安装逻辑统一在 mongo.sh，默认安装最新稳定版 8.0，避免多份实现漂移。
set -Eeuo pipefail
[[ $# -eq 0 ]] || { printf '错误：本脚本不接受参数。\n' >&2; exit 1; }
[[ $(uname -s) == Linux && $EUID -eq 0 ]] \
    || { printf '错误：请在 Linux 上以 root 或 sudo bash 执行。\n' >&2; exit 1; }

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
url=https://raw.githubusercontent.com/BLOSEregedit/shtools/main/basic/mongo.sh
if command -v curl >/dev/null; then
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
        "$url" -o "$scratch/mongo.sh"
elif command -v wget >/dev/null; then
    wget --https-only --timeout=30 --tries=3 -O "$scratch/mongo.sh" "$url"
else
    printf '错误：需要 curl 或 wget 下载安装脚本。\n' >&2
    exit 1
fi
bash "$scratch/mongo.sh" 8.0
