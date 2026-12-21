#!/usr/bin/env bash
# 官方安装依据：https://www.mongodb.com/docs/manual/tutorial/install-mongodb-on-debian/
# 统一安装入口，支持 MongoDB 社区版 9.0（默认，支持 Debian 13+ / Ubuntu 24+）与 8.0（Ubuntu 24+ LTS）；固定所选大版本并安装该大版本官方最新稳定补丁。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包或软件源修改不会自动回滚，请检查上方错误。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./mongo.sh [9.0|8.0]
  sudo bash ./mongo.sh --version <9.0|8.0>
  sudo MONGO_VERSION=<9.0|8.0> bash ./mongo.sh
  sudo bash ./mongo.sh              # 默认安装最新稳定大版本 9.0（全程无交互）
EOF
}

validate_major() {
    case "$1" in
        9.0|8.0) return 0 ;;
        *) fail "不支持的 MongoDB 大版本：${1:-空}；仅支持 9.0、8.0。" ;;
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
            [[ $# -ge 2 ]] || fail '--version 需要指定版本号（9.0 或 8.0）。'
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

MONGO_MAJOR=${cli_major:-${MONGO_VERSION:-}}
if [[ -n $MONGO_MAJOR ]]; then
    validate_major "$MONGO_MAJOR"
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
        repo_distro=debian
        repo_component=main
        ;;
    ubuntu)
        (( major >= 24 )) || fail '需要 Ubuntu 24 或更新版本。'
        codename=${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}
        repo_distro=ubuntu
        repo_component=multiverse
        ;;
    *) fail '仅支持 Debian 和 Ubuntu。' ;;
esac
[[ $codename =~ ^[a-z]+$ ]] || fail '缺少有效发行版代号。'
[[ $EUID -eq 0 ]] || fail '请使用 root 或 sudo bash 执行。'
[[ -d /run/systemd/system ]] || fail '需要运行 systemd 的服务器。'
command -v apt-get >/dev/null || fail '未找到 APT。'

if [[ -z $MONGO_MAJOR ]]; then
    MONGO_MAJOR=9.0
fi
readonly MONGO_MAJOR

# 不处理跨大版本升级，避免影响已有数据目录。
installed_packages=$(dpkg-query -W -f='${binary:Package} ${db:Status-Status} ${Version}\n' 'mongodb-org*' 2>/dev/null || true)
while read -r package status version; do
    [[ $status == installed ]] || continue
    upstream=${version#*:}
    [[ $upstream == "${MONGO_MAJOR}."* ]] \
        || fail "已安装其他大版本的 MongoDB 包：$package ($version)；不会跨大版本升级或删除数据。"
done <<< "$installed_packages"

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
arch=$(dpkg --print-architecture)
source_file=/etc/apt/sources.list.d/mongodb-org-${MONGO_MAJOR}.list
key_file=/usr/share/keyrings/mongodb-server-${MONGO_MAJOR}.gpg
printf 'deb [arch=%s signed-by=%s] https://repo.mongodb.org/apt/%s %s/mongodb-org/%s %s\n' \
    "$arch" "$key_file" "$repo_distro" "$codename" "$MONGO_MAJOR" "$repo_component" > "$scratch/mongodb-org.list"
if [[ -e $source_file ]]; then
    cmp -s "$scratch/mongodb-org.list" "$source_file" || fail "已有不同的 $source_file，请人工核对后再执行。"
fi
for file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $file && $file != "$source_file" ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -F 'repo.mongodb.org' >/dev/null; then
        fail "已有另一份 MongoDB 源：$file；请先消除重复或不同大版本配置。"
    fi
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 目标版本：MongoDB %s；系统：%s；架构：%s。安装依赖并配置官方源（不执行全系统 upgrade）。\n' \
    "$MONGO_MAJOR" "${PRETTY_NAME:-$ID}" "$arch"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl gnupg
if [[ $MONGO_MAJOR == 9.0 ]]; then
    key_url='https://pgp.mongodb.com/server-9.asc'
else
    key_url="https://pgp.mongodb.com/server-${MONGO_MAJOR}.asc"
fi
curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
    "$key_url" -o "$scratch/mongodb.asc"
gpg --batch --yes --dearmor -o "$scratch/mongodb.gpg" "$scratch/mongodb.asc"
chmod 0644 "$scratch/mongodb.gpg"

printf '02 核验官方签名索引并选取 MongoDB %s 稳定包。\n' "$MONGO_MAJOR"
chmod 0755 "$scratch"
# 空目录替代 sourceparts/preferencesparts=-：APT 会把 - 当作 /etc/apt/- 读取并告警。
install -d -m 0755 "$scratch/lists" "$scratch/empty"
# 下载目录归 _apt 所有，apt-get download 才能在沙箱用户下写入，避免 unsandboxed 告警。
install -d -m 0755 -o _apt -g root "$scratch/debs"
printf 'deb [arch=%s signed-by=%s] https://repo.mongodb.org/apt/%s %s/mongodb-org/%s %s\n' \
    "$arch" "$scratch/mongodb.gpg" "$repo_distro" "$codename" "$MONGO_MAJOR" "$repo_component" > "$scratch/mongodb-probe.list"
official_options=(-o "Dir::Etc::sourcelist=$scratch/mongodb-probe.list" -o "Dir::Etc::sourceparts=$scratch/empty"
    -o "Dir::State::lists=$scratch/lists" -o Dir::State::status=/dev/null
    -o Dir::Etc::preferences=/dev/null -o "Dir::Etc::preferencesparts=$scratch/empty")
apt-get "${apt_options[@]}" "${official_options[@]}" -o APT::Update::Error-Mode=any update

major_num=${MONGO_MAJOR%%.*}
minor_num=${MONGO_MAJOR#*.}
packages=(mongodb-org mongodb-org-server)
versions=()
specs=()
all_up_to_date=1
for package in "${packages[@]}"; do
    if ! policy=$(apt-cache "${official_options[@]}" policy "$package"); then
        fail "读取官方源候选版本失败：$package"
    fi
    candidate=$(awk '/Candidate:/ && !found {print $2; found=1}' <<< "$policy")
    candidate_lc=$(printf '%s' "$candidate" | tr '[:upper:]' '[:lower:]')
    [[ $candidate_lc =~ ^${major_num}\.${minor_num}\.[0-9]+([.+-~].*)?$ \
        && ! $candidate_lc =~ (alpha|beta|rc) ]] \
        || fail "无官方稳定候选：$package ${candidate:-无}；请核对发行版和架构是否受官方支持。"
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
[[ ${versions[0]} == "${versions[1]}" ]] \
    || fail '官方 mongodb-org 与 mongodb-org-server 候选版本不一致。'
expected_version=${versions[1]}

if [[ $all_up_to_date -eq 1 ]]; then
    install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/mongodb.gpg" "$key_file"
    install -m 0644 "$scratch/mongodb-org.list" "$source_file"
    printf '03 已是官方最新稳定版 %s，跳过下载与安装。\n' "$expected_version"
else
    (
        cd "$scratch/debs"
        apt-get "${apt_options[@]}" "${official_options[@]}" download "${specs[@]}"
    )
    archives=("$scratch/debs"/*.deb)
    [[ ${#archives[@]} -eq ${#packages[@]} && -f ${archives[0]} && -f ${archives[1]} ]] \
        || fail '未取得全部官方安装包。'

    printf '03 写入官方源并安装 MongoDB %s（已有 mongod 服务可能重启）。\n' "$expected_version"
    install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/mongodb.gpg" "$key_file"
    install -m 0644 "$scratch/mongodb-org.list" "$source_file"
    apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
    apt-get "${apt_options[@]}" --no-remove -y install "${archives[@]}"
fi
apt-get "${apt_options[@]}" clean

printf '04 验证安装、systemd 服务与实际运行版本。\n'
for i in "${!packages[@]}"; do
    installed=$(dpkg-query -W -f='${Version}' "${packages[$i]}")
    [[ $installed == "${versions[$i]}" ]] \
        || fail "${packages[$i]} 已安装版本 $installed 与候选 ${versions[$i]} 不一致。"
done
systemctl daemon-reload
systemctl enable --now mongod
systemctl is-active --quiet mongod
systemctl is-enabled --quiet mongod
mongod_version_output=$(/usr/bin/mongod --version)
runtime_version=$(awk '/^db version / {print $3; exit}' <<< "$mongod_version_output")
expected_upstream=${expected_version%%-*}
[[ $runtime_version == "v${expected_upstream}"* ]] \
    || fail "实际运行版本 ${runtime_version:-未知} 与安装包 $expected_version 不一致。"
printf '%s\n' "$mongod_version_output"
printf '安装完成：MongoDB %s 服务已运行，并已设置开机启动。\n' "$runtime_version"
printf '配置文件：/etc/mongod.conf\n数据目录：/var/lib/mongodb\n默认监听：127.0.0.1:27017（未开启远程访问，未创建业务账号或修改认证）\n'
