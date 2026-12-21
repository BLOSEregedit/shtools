#!/usr/bin/env bash
# 官方安装依据：https://redis.io/docs/latest/operate/oss_and_stack/install/archive/install-redis/install-redis-on-linux/
# 动态安装 Redis 官方 APT 源最新稳定版，不固定大版本或补丁版本。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包或软件源修改不会自动回滚。\n" "$LINENO" >&2' ERR

[[ $# -eq 0 ]] || fail '本脚本不接受参数。'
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

# 不自动卸载冲突服务，避免影响已有数据或业务。
conflicts=$(dpkg-query -W -f='${binary:Package} ${db:Status-Status}\n' \
    valkey-server redis-stack-server 2>/dev/null || true)
while read -r package status; do
    [[ $status != installed ]] || fail "已安装冲突包 $package，请先人工核对；不会自动卸载。"
done <<< "$conflicts"

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
arch=$(dpkg --print-architecture)
source_file=/etc/apt/sources.list.d/redis.list
key_file=/usr/share/keyrings/redis-archive-keyring.gpg
printf 'deb [arch=%s signed-by=%s] https://packages.redis.io/deb %s main\n' \
    "$arch" "$key_file" "$codename" > "$scratch/redis.list"
if [[ -e $source_file ]]; then
    cmp -s "$scratch/redis.list" "$source_file" || fail "已有不同的 $source_file，请人工核对后再执行。"
fi
for file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $file && $file != "$source_file" ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -F 'packages.redis.io' >/dev/null; then
        fail "已有另一份 Redis 源：$file；请先核对重复或不同渠道配置。"
    fi
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 系统：%s；架构：%s。安装依赖并配置 Redis 官方源（不执行全系统 upgrade）。\n' "$PRETTY_NAME" "$arch"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl gnupg
curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 180 \
    https://packages.redis.io/keys/deb -o "$scratch/redis.asc"
gpg --batch --yes --dearmor -o "$scratch/redis.gpg" "$scratch/redis.asc"
install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
install -m 0644 "$scratch/redis.gpg" "$key_file"
install -m 0644 "$scratch/redis.list" "$source_file"

printf '02 从官方签名索引选择最新稳定版 Redis，不固定大版本。\n'
chmod 0755 "$scratch"
# 空目录替代 sourceparts/preferencesparts=-：APT 会把 - 当作 /etc/apt/- 读取并告警。
install -d -m 0755 "$scratch/lists" "$scratch/empty"
# 下载目录归 _apt 所有，apt-get download 才能在沙箱用户下写入，避免 unsandboxed 告警。
install -d -m 0755 -o _apt -g root "$scratch/debs"
official_options=(-o "Dir::Etc::sourcelist=$source_file" -o "Dir::Etc::sourceparts=$scratch/empty"
    -o "Dir::State::lists=$scratch/lists" -o Dir::State::status=/dev/null
    -o Dir::Etc::preferences=/dev/null -o "Dir::Etc::preferencesparts=$scratch/empty")
apt-get "${apt_options[@]}" "${official_options[@]}" -o APT::Update::Error-Mode=any update

packages=(redis redis-server redis-tools)
versions=()
specs=()
all_up_to_date=1
for package in "${packages[@]}"; do
    if ! policy=$(apt-cache "${official_options[@]}" policy "$package"); then
        fail "读取官方源候选版本失败：$package"
    fi
    candidate=$(awk '/Candidate:/ && !found {print $2; found=1}' <<< "$policy")
    candidate_lc=$(printf '%s' "$candidate" | tr '[:upper:]' '[:lower:]')
    [[ $candidate_lc =~ ^([0-9]+:)?[0-9]+\.[0-9]+\.[0-9]+([.+-~].*)?$ \
        && ! $candidate_lc =~ ([.~-](alpha|beta|rc)[.0-9-]*|[-~]m[0-9]) ]] \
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
[[ ${versions[0]} == "${versions[1]}" && ${versions[1]} == "${versions[2]}" ]] \
    || fail '官方 redis、redis-server、redis-tools 候选版本不一致。'
expected_version=${versions[1]}

if [[ $all_up_to_date -eq 1 ]]; then
    printf '03 已是官方最新稳定版 %s，跳过下载与安装。\n' "$expected_version"
else
    (
        cd "$scratch/debs"
        apt-get "${apt_options[@]}" "${official_options[@]}" download "${specs[@]}"
    )
    archives=("$scratch/debs"/*.deb)
    [[ ${#archives[@]} -eq ${#packages[@]} && -f ${archives[0]} ]] || fail '未取得全部官方安装包。'

    printf '03 安装 Redis %s（已有 Redis 服务可能重启）。\n' "$expected_version"
    apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
    apt-get "${apt_options[@]}" --no-remove -y install "${archives[@]}"
fi
apt-get "${apt_options[@]}" clean

printf '04 验证安装、systemd 服务与实际连通性。\n'
for i in "${!packages[@]}"; do
    installed=$(dpkg-query -W -f='${Version}' "${packages[$i]}")
    [[ $installed == "${versions[$i]}" ]] || fail "${packages[$i]} 已安装版本 $installed 与候选 ${versions[$i]} 不一致。"
done
systemctl enable --now redis-server
systemctl is-active --quiet redis-server
systemctl is-enabled --quiet redis-server
ping_reply=$(/usr/bin/redis-cli ping)
[[ $ping_reply == PONG ]] || fail "redis-cli ping 校验失败：${ping_reply:-无响应}。"
runtime_version=$(/usr/bin/redis-cli INFO server | tr -d '\r' | awk -F: '$1 == "redis_version" {print $2; exit}')
expected_upstream=${expected_version#*:}
expected_upstream=${expected_upstream%%-*}
[[ $runtime_version == "$expected_upstream" ]] \
    || fail "实际运行版本 ${runtime_version:-未知} 与安装包 $expected_version 不一致。"
/usr/bin/redis-server --version
printf '安装完成：Redis %s 服务已运行，并已设置开机启动。\n' "$runtime_version"
printf '配置文件：/etc/redis/redis.conf\n默认监听：127.0.0.1:6379（未开启远程访问，未修改认证或防火墙）\n'
