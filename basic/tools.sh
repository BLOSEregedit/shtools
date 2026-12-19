#!/usr/bin/env bash
# 使用 Debian / Ubuntu 官方源按需安装 CDN 与网络链路诊断工具（不传参默认安装全部）。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包修改不会自动回滚。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./tools.sh                                 # 安装全部 CDN 诊断工具
  sudo bash ./tools.sh curl wget mtr dig               # 仅安装指定工具
  bash ./tools.sh --help

可选工具：
  curl wget mtr dig openssl whois nc tcpdump jq
EOF
}

if [[ $# -eq 1 && ( $1 == -h || $1 == --help ) ]]; then
    usage
    exit 0
fi

all_tools=(curl wget mtr dig openssl whois nc tcpdump jq)
selected_tools=()
if [[ $# -eq 0 ]]; then
    selected_tools=("${all_tools[@]}")
else
    for arg in "$@"; do
        case "$arg" in
            curl|wget|mtr|dig|openssl|whois|nc|tcpdump|jq)
                dup=0
                for existing in "${selected_tools[@]+"${selected_tools[@]}"}"; do
                    if [[ $existing == "$arg" ]]; then
                        dup=1
                        break
                    fi
                done
                if [[ $dup -eq 0 ]]; then
                    selected_tools+=("$arg")
                fi
                ;;
            *)
                fail "不支持的诊断工具：$arg；仅支持：${all_tools[*]}。"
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

packages=(ca-certificates)
for tool in "${selected_tools[@]}"; do
    case "$tool" in
        mtr) packages+=(mtr-tiny) ;;
        dig) packages+=(dnsutils) ;;
        nc) packages+=(netcat-openbsd) ;;
        *) packages+=("$tool") ;;
    esac
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

printf '01 系统：%s。按需安装 CDN 与网络诊断工具（%s），不执行全系统升级。\n' \
    "${PRETTY_NAME:-$ID $VERSION_ID}" "${selected_tools[*]}"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install "${packages[@]}"
apt-get "${apt_options[@]}" clean

printf '02 验证已选诊断命令。\n'
for cmd in "${selected_tools[@]}"; do
    command -v "$cmd" >/dev/null || fail "安装后未找到命令：$cmd"
    case "$cmd" in
        curl) ver=$(curl --version | awk 'NR==1 {print $1, $2}'); printf '  curl：%s\n' "$ver" ;;
        wget) ver=$(wget --version | awk 'NR==1 {print $1, $2, $3}'); printf '  wget：%s\n' "$ver" ;;
        mtr) ver=$(mtr --version | awk 'NR==1 {print $0}'); printf '  mtr：%s\n' "$ver" ;;
        dig) ver=$(dig -v 2>&1 | awk 'NR==1 {print $0}'); printf '  dig：%s\n' "$ver" ;;
        openssl) ver=$(openssl version); printf '  openssl：%s\n' "$ver" ;;
        tcpdump) ver=$(tcpdump --version 2>&1 | awk 'NR==1 {print $0}'); printf '  tcpdump：%s\n' "$ver" ;;
        jq) ver=$(jq --version); printf '  jq：%s\n' "$ver" ;;
        whois|nc) printf '  %s：已就绪\n' "$cmd" ;;
    esac
done
printf '安装完成：已选 CDN 与网络诊断工具已就绪。\n'
