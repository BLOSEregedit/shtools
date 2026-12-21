#!/usr/bin/env bash
# 官方安装依据：https://dev.mysql.com/doc/mysql-apt-repo-quick-guide/en/
# 官方 GPG 密钥：https://repo.mysql.com/RPM-GPG-KEY-mysql-2025
# 通过 Oracle 官方 APT 源无交互安装 MySQL 社区版（8.4 LTS 或 innovation 创新版）。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包或软件源修改不会自动回滚，请检查上方错误。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./mysql.sh [8.4|innovation]
  sudo bash ./mysql.sh --version <8.4|innovation>
  sudo MYSQL_VERSION=<8.4|innovation> bash ./mysql.sh
  sudo bash ./mysql.sh              # 默认安装最新创新通道 innovation（全程无交互）
EOF
}

validate_channel() {
    case "$1" in
        8.4|innovation) return 0 ;;
        *) fail "不支持的 MySQL 版本通道：${1:-空}；仅支持 innovation（默认最新）或 8.4（LTS）。" ;;
    esac
}

cli_version=''
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --version)
            [[ $# -ge 2 ]] || fail '--version 需要指定版本通道（8.4 或 innovation）。'
            [[ -z $cli_version ]] || fail '版本通道只能指定一次。'
            cli_version=$2
            shift 2
            ;;
        --version=*)
            [[ -z $cli_version ]] || fail '版本通道只能指定一次。'
            cli_version=${1#*=}
            shift
            ;;
        -*)
            fail "未知参数：$1"
            ;;
        *)
            [[ -z $cli_version ]] || fail '本脚本只接受一个版本参数。'
            cli_version=$1
            shift
            ;;
    esac
done

MYSQL_CHANNEL=${cli_version:-${MYSQL_VERSION:-}}
if [[ -n $MYSQL_CHANNEL ]]; then
    validate_channel "$MYSQL_CHANNEL"
fi

[[ $(uname -s) == Linux ]] || fail '仅支持 Linux。'
[[ -r /etc/os-release ]] || fail '无法识别系统。'
. /etc/os-release
major=${VERSION_ID%%.*}
[[ $major =~ ^[0-9]+$ ]] || fail '无法识别系统主版本。'
case "$ID" in
    debian)
        (( major >= 13 )) || fail '需要 Debian 13 或更新版本。'
        codename=${VERSION_CODENAME:-}
        ;;
    ubuntu)
        (( major >= 24 )) || fail '需要 Ubuntu 24 或更新版本。'
        codename=${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}
        ;;
    *) fail '仅支持 Debian 和 Ubuntu。' ;;
esac
[[ $codename =~ ^[a-z]+$ ]] || fail '缺少有效发行版代号。'
[[ $EUID -eq 0 ]] || fail '请使用 root 或 sudo bash 执行。'
[[ -d /run/systemd/system ]] || fail '需要运行 systemd 的服务器。'
command -v apt-get >/dev/null || fail '未找到 APT。'

if [[ -z $MYSQL_CHANNEL ]]; then
    MYSQL_CHANNEL=innovation
fi
readonly MYSQL_CHANNEL

case "$MYSQL_CHANNEL" in
    8.4)
        channel_component=mysql-8.4-lts
        channel_label='8.4 LTS'
        ;;
    innovation)
        channel_component=mysql-innovation
        channel_label='Innovation'
        ;;
esac

# 不自动卸载 MariaDB 或跨大版本/跨通道替换已有 MySQL，避免影响现有数据。
installed_db=$(dpkg-query -W -f='${binary:Package} ${db:Status-Status} ${Version}\n' \
    'mariadb-server*' 'mysql-server*' 'mysql-community-server*' 2>/dev/null || true)
while read -r package status ver; do
    [[ $status == installed ]] || continue
    case "$package" in
        mariadb-server|mariadb-server-*)
            fail "已安装冲突数据库 $package，请先人工核对；不会自动卸载。"
            ;;
        mysql-server|mysql-server-*|mysql-community-server|mysql-community-server-*)
            if [[ $MYSQL_CHANNEL == 8.4 ]]; then
                [[ $ver =~ ^([0-9]+:)?8\.4\. ]] || fail "已安装冲突的 MySQL 版本：$package ($ver)；目标通道为 8.4，请先人工核对。"
            else
                [[ $ver =~ ^([0-9]+:)?([9]|[1-9][0-9]+)\. ]] || fail "已安装冲突的 MySQL 版本：$package ($ver)；目标通道为 innovation，请先人工核对。"
            fi
            ;;
    esac
done <<< "$installed_db"

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
arch=$(dpkg --print-architecture)
source_file=/etc/apt/sources.list.d/mysql.list
key_file=/usr/share/keyrings/mysql-apt-archive-keyring.gpg
printf 'deb [arch=%s signed-by=%s] https://repo.mysql.com/apt/%s %s %s\n' \
    "$arch" "$key_file" "$ID" "$codename" "$channel_component" > "$scratch/mysql.list"
if [[ -e $source_file ]]; then
    cmp -s "$scratch/mysql.list" "$source_file" || fail "已有不同的 $source_file，请人工核对后再执行。"
fi
for file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $file && $file != "$source_file" ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -F 'repo.mysql.com' >/dev/null; then
        fail "已有另一份 MySQL 官方源：$file；请先核对重复或不同通道配置。"
    fi
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 系统：%s；架构：%s；目标通道：MySQL %s。安装依赖并配置官方源（不执行全系统 upgrade）。\n' \
    "$PRETTY_NAME" "$arch" "$channel_label"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl gnupg
curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
    https://repo.mysql.com/RPM-GPG-KEY-mysql-2025 -o "$scratch/mysql.asc"
gpg --batch --yes --dearmor -o "$scratch/mysql.gpg" "$scratch/mysql.asc"
install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
install -m 0644 "$scratch/mysql.gpg" "$key_file"
install -m 0644 "$scratch/mysql.list" "$source_file"

printf '02 核验官方签名索引并选取 MySQL %s 最新稳定包。\n' "$channel_label"
chmod 0755 "$scratch"
# 空目录替代 sourceparts/preferencesparts=-：APT 会把 - 当作 /etc/apt/- 读取并告警。
install -d -m 0755 "$scratch/lists" "$scratch/empty"
# 下载目录归 _apt 所有，apt-get download 才能在沙箱用户下写入，避免 unsandboxed 告警。
install -d -m 0755 -o _apt -g root "$scratch/debs"
official_options=(-o "Dir::Etc::sourcelist=$source_file" -o "Dir::Etc::sourceparts=$scratch/empty"
    -o "Dir::State::lists=$scratch/lists" -o Dir::State::status=/dev/null
    -o Dir::Etc::preferences=/dev/null -o "Dir::Etc::preferencesparts=$scratch/empty")
apt-get "${apt_options[@]}" "${official_options[@]}" -o APT::Update::Error-Mode=any update

packages=(mysql-community-server mysql-community-client)
versions=()
specs=()
all_up_to_date=1
for package in "${packages[@]}"; do
    if ! policy=$(apt-cache "${official_options[@]}" policy "$package"); then
        fail "读取官方源候选版本失败：$package"
    fi
    candidate=$(awk '/Candidate:/ && !found {print $2; found=1}' <<< "$policy")
    candidate_lc=$(printf '%s' "$candidate" | tr '[:upper:]' '[:lower:]')
    if [[ $candidate_lc =~ [.~-](alpha|beta|rc|dmr)[.0-9-]* ]]; then
        fail "拒绝预发行候选：$package ${candidate:-无}"
    fi
    if [[ $MYSQL_CHANNEL == 8.4 ]]; then
        [[ $candidate_lc =~ ^8\.4\.[0-9]+([.+-~].*)?$ ]] \
            || fail "无符合 8.4 LTS 通道的官方稳定候选：$package ${candidate:-无}"
    else
        [[ $candidate_lc =~ ^([9]|[1-9][0-9]+)\.[0-9]+\.[0-9]+([.+-~].*)?$ ]] \
            || fail "无符合 innovation 通道的官方稳定候选：$package ${candidate:-无}"
    fi
    installed=''
    pkg_state=$(dpkg-query -W -f='${db:Status-Status} ${Version}\n' "$package" 2>/dev/null || true)
    read -r pkg_status pkg_ver <<< "$pkg_state"
    if [[ $pkg_status == installed ]]; then
        installed=$pkg_ver
    fi
    if [[ -n $installed ]] && dpkg --compare-versions "$installed" gt "$candidate"; then
        fail "已安装的 $package $installed 高于官方候选 $candidate，不自动降级。"
    fi
    if [[ $installed != "$candidate" ]]; then
        all_up_to_date=0
    fi
    versions+=("$candidate")
    specs+=("$package=$candidate")
    printf '  %s：%s\n' "$package" "$candidate"
done
[[ ${versions[0]} == "${versions[1]}" ]] || fail '官方服务端和客户端候选版本不一致。'
expected_version=${versions[0]}

if [[ $all_up_to_date -eq 1 ]]; then
    printf '03 已是官方最新稳定版 %s，跳过下载与安装。\n' "$expected_version"
else
    (
        cd "$scratch/debs"
        apt-get "${apt_options[@]}" "${official_options[@]}" download "${specs[@]}"
    )
    archives=("$scratch/debs"/*.deb)
    [[ ${#archives[@]} -eq ${#packages[@]} && -f ${archives[0]} && -f ${archives[1]} ]] || fail '未取得全部官方安装包。'

    printf '03 无交互安装 MySQL %s（已有同通道服务可能重启）。\n' "$expected_version"
    apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
    apt-get "${apt_options[@]}" --no-remove -y install "${archives[@]}"
fi
apt-get "${apt_options[@]}" clean

printf '04 验证安装包版本、systemd 服务与实际运行版本。\n'
for i in "${!packages[@]}"; do
    installed=$(dpkg-query -W -f='${Version}' "${packages[$i]}")
    [[ $installed == "${versions[$i]}" ]] || fail "${packages[$i]} 已安装版本 $installed 与候选 ${versions[$i]} 不一致。"
done
systemctl enable --now mysql
systemctl is-active --quiet mysql
systemctl is-enabled --quiet mysql
mysqld_out=$(/usr/sbin/mysqld --version)
runtime_version=$(awk '{for (i=1; i<=NF; i++) if ($i == "Ver" && i < NF) {print $(i+1); exit}}' <<< "$mysqld_out")
runtime_version=${runtime_version%%-*}
expected_upstream=${expected_version#*:}
expected_upstream=${expected_upstream%%-*}
[[ $expected_upstream == "$runtime_version" || $expected_upstream == "${runtime_version}."* ]] \
    || fail "实际运行版本 ${runtime_version:-未知} 与安装包 $expected_version 不一致。"
printf '%s\n' "$mysqld_out"
printf '安装完成：MySQL %s（通道：%s）服务已运行，并已设置开机启动。\n' "$runtime_version" "$channel_label"
printf '默认监听：127.0.0.1:3306（保持默认本机监听与系统认证，未设置弱密码，未修改防火墙）\n'
