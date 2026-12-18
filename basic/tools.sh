#!/usr/bin/env bash
# 使用 Debian / Ubuntu 官方源安装常用服务器排障与运维工具。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包修改不会自动回滚。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./tools.sh
  bash ./tools.sh --help
EOF
}

if [[ $# -eq 1 && ( $1 == -h || $1 == --help ) ]]; then
    usage
    exit 0
fi
[[ $# -eq 0 ]] || fail '本脚本不接受参数。'
[[ $(uname -s) == Linux ]] || fail '仅支持 Linux。'
[[ -r /etc/os-release ]] || fail '无法识别系统。'
. /etc/os-release
major=${VERSION_ID%%.*}
[[ $major =~ ^[0-9]+$ ]] || fail '无法识别系统主版本。'
case "$ID" in
    debian) (( major >= 13 )) || fail '需要 Debian 13 或更新版本。' ;;
    ubuntu) (( major >= 24 )) || fail '需要 Ubuntu 24 或更新版本。' ;;
    *) fail '仅支持 Debian 和 Ubuntu。' ;;
esac
[[ $EUID -eq 0 ]] || fail '请使用 root 或 sudo bash 执行。'
command -v apt-get >/dev/null || fail '未找到 APT。'

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
packages=(ca-certificates curl mtr-tiny dnsutils jq rsync htop nload screen tmux unzip sqlite3 aria2)

printf '01 系统：%s。更新官方源索引并安装常用排障运维工具，不执行全系统升级。\n' "${PRETTY_NAME:-$ID $VERSION_ID}"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install "${packages[@]}"

printf '02 验证关键命令。\n'
for cmd in curl mtr dig jq rsync tmux sqlite3; do
    command -v "$cmd" >/dev/null || fail "安装后未找到命令：$cmd"
done
curl_ver=$(curl --version | awk 'NR==1 {print $1, $2}')
mtr_ver=$(mtr --version | awk 'NR==1 {print $0}')
dig_ver=$(dig -v 2>&1 | awk 'NR==1 {print $0}')
jq_ver=$(jq --version)
rsync_ver=$(rsync --version | awk 'NR==1 {print $1, $2, $3}')
tmux_ver=$(tmux -V)
sqlite_ver=$(sqlite3 --version | awk '{print $1}')

printf '  curl：%s\n' "$curl_ver"
printf '  mtr：%s\n' "$mtr_ver"
printf '  dig：%s\n' "$dig_ver"
printf '  jq：%s\n' "$jq_ver"
printf '  rsync：%s\n' "$rsync_ver"
printf '  tmux：%s\n' "$tmux_ver"
printf '  sqlite3：%s\n' "$sqlite_ver"
printf '安装完成：常用排障与运维工具已就绪。\n'
