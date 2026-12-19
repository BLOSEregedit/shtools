#!/usr/bin/env bash
# 使用 Debian / Ubuntu 官方源按需安装文件与本地数据工具（不传参默认安装全部）。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包修改不会自动回滚。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./utils.sh                         # 安装全部文件工具（unzip rsync sqlite3）
  sudo bash ./utils.sh unzip sqlite3           # 仅安装指定工具
  bash ./utils.sh --help

可选工具：
  unzip rsync sqlite3
EOF
}

if [[ $# -eq 1 && ( $1 == -h || $1 == --help ) ]]; then
    usage
    exit 0
fi

all_utils=(unzip rsync sqlite3)
selected_utils=()
if [[ $# -eq 0 ]]; then
    selected_utils=("${all_utils[@]}")
else
    for arg in "$@"; do
        case "$arg" in
            unzip|rsync|sqlite3)
                dup=0
                for existing in "${selected_utils[@]+"${selected_utils[@]}"}"; do
                    if [[ $existing == "$arg" ]]; then
                        dup=1
                        break
                    fi
                done
                if [[ $dup -eq 0 ]]; then
                    selected_utils+=("$arg")
                fi
                ;;
            *)
                fail "不支持的工具：$arg；仅支持：${all_utils[*]}。"
                ;;
        esac
    done
fi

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

printf '01 系统：%s。按需安装文件与本地数据工具（%s），不执行全系统升级。\n' \
    "${PRETTY_NAME:-$ID $VERSION_ID}" "${selected_utils[*]}"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install "${selected_utils[@]}"
apt-get "${apt_options[@]}" clean

printf '02 验证已选命令。\n'
for cmd in "${selected_utils[@]}"; do
    command -v "$cmd" >/dev/null || fail "安装后未找到命令：$cmd"
    case "$cmd" in
        unzip) ver=$(unzip -v | awk 'NR==1 {print $1, $2}'); printf '  unzip：%s\n' "$ver" ;;
        rsync) ver=$(rsync --version | awk 'NR==1 {print $1, $2, $3}'); printf '  rsync：%s\n' "$ver" ;;
        sqlite3) ver=$(sqlite3 --version | awk '{print $1}'); printf '  sqlite3：%s\n' "$ver" ;;
    esac
done
printf '安装完成：已选文件与本地数据工具已就绪。\n'
