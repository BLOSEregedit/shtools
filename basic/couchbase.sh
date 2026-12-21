#!/usr/bin/env bash
# 官方安装依据：https://docs.couchbase.com/server/current/install/ubuntu-debian-install.html
# 官方 APT 仓库：https://packages.couchbase.com/repos/debian (suite: linux)
# 通过官方 APT 源安装 Couchbase Server 社区版（couchbase-server-community），避免企业版商业许可风险。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包或软件源修改不会自动回滚，请检查上方错误。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./couchbase.sh [8.0|7.6]
  sudo bash ./couchbase.sh --version <8.0|7.6>
  sudo COUCHBASE_VERSION=<8.0|7.6> bash ./couchbase.sh
  sudo bash ./couchbase.sh              # 默认安装最新稳定大版本 8.0（全程无交互）
EOF
}

validate_major() {
    case "$1" in
        8.0|7.6) return 0 ;;
        *) fail "不支持的 Couchbase 社区版大版本：${1:-空}；仅支持 8.0（默认）或 7.6。" ;;
    esac
}

cli_major=''
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --version)
            [[ $# -ge 2 ]] || fail '--version 需要指定大版本（8.0 或 7.6）。'
            [[ -z $cli_major ]] || fail '版本号只能指定一次。'
            cli_major=$2
            shift 2
            ;;
        --version=*)
            [[ -z $cli_major ]] || fail '版本号只能指定一次。'
            cli_major=${1#*=}
            shift
            ;;
        -*)
            fail "未知参数：$1"
            ;;
        *)
            [[ -z $cli_major ]] || fail '本脚本只接受一个版本参数。'
            cli_major=$1
            shift
            ;;
    esac
done

COUCHBASE_MAJOR=${cli_major:-${COUCHBASE_VERSION:-}}
if [[ -n $COUCHBASE_MAJOR ]]; then
    validate_major "$COUCHBASE_MAJOR"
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

if [[ -z $COUCHBASE_MAJOR ]]; then
    COUCHBASE_MAJOR=8.0
fi
readonly COUCHBASE_MAJOR

# 避免与企业版或不同大版本社区版冲突，不自动卸载或跨大版本迁移。
installed_cb=$(dpkg-query -W -f='${binary:Package} ${db:Status-Status} ${Version}\n' \
    couchbase-server couchbase-server-community 2>/dev/null || true)
while read -r package status ver; do
    [[ $status == installed ]] || continue
    if [[ $package == couchbase-server ]]; then
        fail "已安装企业版 $package ($ver)，请先人工核对；本脚本仅管理社区版，不会自动卸载。"
    fi
    if [[ $package == couchbase-server-community ]]; then
        case "$ver" in
            "${COUCHBASE_MAJOR}."*) ;;
            *) fail "已安装其他大版本：$package ($ver)；目标为 $COUCHBASE_MAJOR，不会自动迁移。" ;;
        esac
    fi
done <<< "$installed_cb"

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
arch=$(dpkg --print-architecture)
source_file=/etc/apt/sources.list.d/couchbase.list
key_file=/usr/share/keyrings/couchbase-archive-keyring.gpg
printf 'deb [arch=%s signed-by=%s] https://packages.couchbase.com/repos/debian linux main\n' \
    "$arch" "$key_file" > "$scratch/couchbase.list"
if [[ -e $source_file ]]; then
    cmp -s "$scratch/couchbase.list" "$source_file" || fail "已有不同的 $source_file，请人工核对后再执行。"
fi
for file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $file && $file != "$source_file" ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -F 'packages.couchbase.com' >/dev/null; then
        fail "已有另一份 Couchbase 官方源：$file；请先核对重复或企业版源配置。"
    fi
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 系统：%s；架构：%s；目标版本：Couchbase 社区版 %s。安装依赖并配置官方源（不执行全系统 upgrade）。\n' \
    "$PRETTY_NAME" "$arch" "$COUCHBASE_MAJOR"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl gnupg
curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
    https://packages.couchbase.com/releases/couchbase-release/couchbase-release-1.0-noarch.deb -o "$scratch/couchbase-release.deb"
dpkg-deb --fsys-tarfile "$scratch/couchbase-release.deb" > "$scratch/couchbase-release.tar"
tar -xOf "$scratch/couchbase-release.tar" ./usr/share/keyrings/couchbase-repokey.asc > "$scratch/couchbase.asc"
rm -f -- "$scratch/couchbase-release.deb" "$scratch/couchbase-release.tar"
gpg --batch --yes --dearmor -o "$scratch/couchbase.gpg" "$scratch/couchbase.asc"
chmod 0644 "$scratch/couchbase.gpg"

printf '02 核验官方签名索引并选取 Couchbase 社区版 %s 最新稳定包。\n' "$COUCHBASE_MAJOR"
chmod 0755 "$scratch"
# 空目录替代 sourceparts/preferencesparts=-：APT 会把 - 当作 /etc/apt/- 读取并告警。
install -d -m 0755 "$scratch/lists" "$scratch/empty"
# 下载目录归 _apt 所有，apt-get download 才能在沙箱用户下写入，避免 unsandboxed 告警。
install -d -m 0755 -o _apt -g root "$scratch/debs"
printf 'deb [arch=%s signed-by=%s] https://packages.couchbase.com/repos/debian linux main\n' \
    "$arch" "$scratch/couchbase.gpg" > "$scratch/couchbase-probe.list"
official_options=(-o "Dir::Etc::sourcelist=$scratch/couchbase-probe.list" -o "Dir::Etc::sourceparts=$scratch/empty"
    -o "Dir::State::lists=$scratch/lists" -o Dir::State::status=/dev/null
    -o Dir::Etc::preferences=/dev/null -o "Dir::Etc::preferencesparts=$scratch/empty")
apt-get "${apt_options[@]}" "${official_options[@]}" -o APT::Update::Error-Mode=any update

package=couchbase-server-community
if ! madison_out=$(apt-cache "${official_options[@]}" madison "$package"); then
    fail "读取官方源候选版本失败：$package"
fi
candidate=''
case "$COUCHBASE_MAJOR" in
    8.0) major_re='^8\.0\.[0-9]+([.+-~].*)?$' ;;
    7.6) major_re='^7\.6\.[0-9]+([.+-~].*)?$' ;;
esac
while IFS= read -r ver; do
    [[ -n $ver ]] || continue
    ver_lc=$(printf '%s' "$ver" | tr '[:upper:]' '[:lower:]')
    if [[ $ver_lc =~ [.~-](alpha|beta|rc|dp)[.0-9-]* ]]; then
        continue
    fi
    if [[ ! $ver_lc =~ $major_re ]]; then
        continue
    fi
    if [[ -z $candidate ]] || dpkg --compare-versions "$ver" gt "$candidate"; then
        candidate=$ver
    fi
done < <(awk -F'|' 'NF >= 2 {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2}' <<< "$madison_out")

[[ -n $candidate ]] || fail "无符合 $COUCHBASE_MAJOR 的官方社区版稳定候选；请核对发行版和架构是否受官方支持。"
installed=''
pkg_state=$(dpkg-query -W -f='${db:Status-Status} ${Version}\n' "$package" 2>/dev/null || true)
read -r pkg_status pkg_ver <<< "$pkg_state"
if [[ $pkg_status == installed ]]; then
    installed=$pkg_ver
fi
if [[ -n $installed ]] && dpkg --compare-versions "$installed" gt "$candidate"; then
    fail "已安装的 $package $installed 高于官方候选 $candidate，不自动降级。"
fi
printf '  %s：%s\n' "$package" "$candidate"

if [[ $installed == "$candidate" ]]; then
    install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/couchbase.gpg" "$key_file"
    install -m 0644 "$scratch/couchbase.list" "$source_file"
    printf '03 已是官方最新稳定版 %s，跳过下载与安装。\n' "$candidate"
else
    (
        cd "$scratch/debs"
        apt-get "${apt_options[@]}" "${official_options[@]}" download "$package=$candidate"
    )
    archives=("$scratch/debs"/*.deb)
    [[ ${#archives[@]} -eq 1 && -f ${archives[0]} ]] || fail '未取得官方安装包。'

    printf '03 写入官方源并安装 Couchbase 社区版 %s（已有同大版本服务可能重启）。\n' "$candidate"
    install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/couchbase.gpg" "$key_file"
    install -m 0644 "$scratch/couchbase.list" "$source_file"
    apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
    apt-get "${apt_options[@]}" --no-remove -y install "${archives[@]}"
fi
apt-get "${apt_options[@]}" clean

printf '04 验证安装包版本与 systemd 服务状态。\n'
installed=$(dpkg-query -W -f='${Version}' "$package")
[[ $installed == "$candidate" ]] || fail "$package 已安装版本 $installed 与候选 $candidate 不一致。"
systemctl enable --now couchbase-server
systemctl is-active --quiet couchbase-server
systemctl is-enabled --quiet couchbase-server
printf '安装完成：Couchbase Server 社区版 %s 服务已运行，并已设置开机启动。\n' "$candidate"
printf '请通过浏览器访问 http://<服务器IP>:8091 完成集群与管理员初始化（未设置默认弱密码，未修改防火墙）。\n'
