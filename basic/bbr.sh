#!/usr/bin/env bash
# 官方依据：https://xanmod.org/
# 安装 XanMod 内核并配置 BBRv3（fq_pie + bbr），默认不自动重启。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的包或软件源修改不会自动回滚。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./bbr.sh
  sudo bash ./bbr.sh --lts        # 安装 XanMod LTS 长期支持内核分支
  sudo bash ./bbr.sh --reboot     # 安装完成后自动重启切换内核
  bash ./bbr.sh --help
EOF
}

auto_reboot=0
kernel_branch=main
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --lts)
            kernel_branch=lts
            shift
            ;;
        --reboot)
            auto_reboot=1
            shift
            ;;
        *)
            fail "未知参数：$1"
            ;;
    esac
done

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
command -v dpkg >/dev/null || fail '未找到 dpkg。'
arch=$(dpkg --print-architecture)
[[ $arch == amd64 ]] || fail "XanMod 内核仅支持 amd64 架构，当前架构：$arch。"
[[ -r /proc/cpuinfo ]] || fail '无法读取 /proc/cpuinfo。'

flags=$(awk -F: '/^flags[[:space:]]*:/ {print $2; exit}' /proc/cpuinfo)
[[ -n $flags ]] || fail '无法从 /proc/cpuinfo 读取 CPU 特性标志。'
padded_flags=" $flags "
has_all_flags() {
    local flag
    for flag in "$@"; do
        [[ $padded_flags == *" $flag "* ]] || return 1
    done
}

level=0
if has_all_flags lm cmov cx8 fpu fxsr mmx syscall sse2; then
    level=1
fi
if [[ $level -eq 1 ]] && has_all_flags cx16 popcnt sse4_1 sse4_2 ssse3 \
    && [[ $padded_flags == *" lahf_lm "* || $padded_flags == *" lahf "* ]]; then
    level=2
fi
if [[ $level -eq 2 ]] && has_all_flags avx avx2 bmi1 bmi2 f16c fma abm movbe xsave; then
    level=3
fi
if [[ $level -eq 3 ]] && has_all_flags avx512f avx512bw avx512cd avx512dq avx512vl; then
    level=4
fi
(( level > 0 )) || fail '当前 CPU 不支持 XanMod x64v1..x64v4。'

# 按 XanMod 官方最新包策略映射：
# 1. 官方不发布 x64v4 独立包，x64v4 CPU 统一使用 x64v3；
# 2. x64v1 仅在 LTS 分支提供（linux-xanmod-lts-x64v1）。
pkg_level=$level
if (( pkg_level > 3 )); then
    pkg_level=3
fi
if (( pkg_level == 1 )) && [[ $kernel_branch == main ]]; then
    kernel_branch=lts
fi
if [[ $kernel_branch == lts ]]; then
    package="linux-xanmod-lts-x64v${pkg_level}"
else
    package="linux-xanmod-x64v${pkg_level}"
fi

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
source_file=/etc/apt/sources.list.d/xanmod-release.list
key_file=/etc/apt/keyrings/xanmod-archive-keyring.gpg
printf 'deb [arch=amd64 signed-by=%s] https://deb.xanmod.org %s main\n' \
    "$key_file" "$codename" > "$scratch/xanmod-release.list"
if [[ -e $source_file ]]; then
    cmp -s "$scratch/xanmod-release.list" "$source_file" || fail "已有不同的 $source_file，请人工核对后再执行。"
fi
for file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $file && $file != "$source_file" ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -F 'deb.xanmod.org' >/dev/null; then
        fail "已有另一份 XanMod 源：$file；请先核对重复或不同渠道配置。"
    fi
done

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 系统：%s；架构：%s；CPU 级别：x64v%s（目标包：%s）。安装依赖并配置 XanMod 官方源，不执行全系统升级。\n' \
    "${PRETTY_NAME:-$ID $VERSION_ID}" "$arch" "$level" "$package"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl gnupg

# 优先按 XanMod 官方 40 位指纹从 Ubuntu 公钥服务器拉取，避免云机房 IP 触发 GitLab 429 限流；失败回退官方直链。
if ! curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 --connect-timeout 15 --max-time 30 \
    'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xD38D7D1DA1349567ADED882D86F7D09EE734E623' \
    -o "$scratch/xanmod.asc"; then
    printf '主密钥地址下载失败，尝试官方备用地址...\n'
    curl --proto '=https' --proto-redir '=https' -fsSL --connect-timeout 15 --max-time 30 \
        https://dl.xanmod.org/archive.key -o "$scratch/xanmod.asc" \
        || fail '下载 XanMod GPG 密钥失败（主地址和备用地址均不可用）。'
fi
gpg --batch --yes --dearmor -o "$scratch/xanmod.gpg" "$scratch/xanmod.asc"
chmod 0644 "$scratch/xanmod.gpg"

printf '02 从隔离官方索引核验 %s 候选包并下载。\n' "$package"
chmod 0755 "$scratch"
# 空目录替代 sourceparts/preferencesparts=-：APT 会把 - 当作 /etc/apt/- 读取并告警。
install -d -m 0755 "$scratch/lists" "$scratch/empty"
# 下载目录归 _apt 所有，apt-get download 才能在沙箱用户下写入，避免 unsandboxed 告警。
install -d -m 0755 -o _apt -g root "$scratch/debs"
printf 'deb [arch=amd64 signed-by=%s] https://deb.xanmod.org %s main\n' \
    "$scratch/xanmod.gpg" "$codename" > "$scratch/xanmod-probe.list"
official_options=(-o "Dir::Etc::sourcelist=$scratch/xanmod-probe.list" -o "Dir::Etc::sourceparts=$scratch/empty"
    -o "Dir::State::lists=$scratch/lists" -o Dir::State::status=/dev/null
    -o Dir::Etc::preferences=/dev/null -o "Dir::Etc::preferencesparts=$scratch/empty")
apt-get "${apt_options[@]}" "${official_options[@]}" -o APT::Update::Error-Mode=any update
if ! policy=$(apt-cache "${official_options[@]}" policy "$package"); then
    fail "读取官方源候选版本失败：$package"
fi
candidate=$(awk '/Candidate:/ && !found {print $2; found=1}' <<< "$policy")
[[ -n $candidate && $candidate != '(none)' && $candidate =~ ^([0-9]+:)?[0-9]+\.[0-9]+([.~+-].*)?$ ]] \
    || fail "无有效官方候选包：$package ${candidate:-无}。"
printf '  %s：%s\n' "$package" "$candidate"
installed=''
pkg_state=$(dpkg-query -W -f='${db:Status-Status} ${Version}\n' "$package" 2>/dev/null || true)
read -r pkg_status pkg_ver <<< "$pkg_state"
if [[ $pkg_status == installed ]]; then
    installed=$pkg_ver
fi
if [[ -n $installed ]] && dpkg --compare-versions "$installed" gt "$candidate"; then
    fail "已安装的 $package $installed 高于官方候选 $candidate，不自动降级。"
fi
if [[ $installed == "$candidate" ]]; then
    install -d -m 0755 /etc/apt/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/xanmod.gpg" "$key_file"
    install -m 0644 "$scratch/xanmod-release.list" "$source_file"
    printf '03 已是官方最新稳定版 %s，跳过下载与安装。\n' "$candidate"
else
    (
        cd "$scratch/debs"
        apt-get "${apt_options[@]}" "${official_options[@]}" download "$package=$candidate"
    )
    archives=("$scratch/debs"/*.deb)
    [[ ${#archives[@]} -eq 1 && -f ${archives[0]} ]] || fail "未取得官方安装包：$package"

    printf '03 写入官方源并安装 %s。\n' "$package"
    install -d -m 0755 /etc/apt/keyrings /etc/apt/sources.list.d
    install -m 0644 "$scratch/xanmod.gpg" "$key_file"
    install -m 0644 "$scratch/xanmod-release.list" "$source_file"
    apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
    apt-get "${apt_options[@]}" --no-remove -y install "${archives[@]}"
    [[ $(dpkg-query -W -f='${Version}' "$package" 2>/dev/null || true) == "$candidate" ]] \
        || fail "安装版本与官方候选不一致：$package"
fi
apt-get "${apt_options[@]}" clean

printf '04 写入 BBR sysctl 配置。\n'
sysctl_file=/etc/sysctl.d/99-shtools-bbr.conf
install -d -m 0755 /etc/sysctl.d
cat > "$scratch/99-shtools-bbr.conf" <<'EOF'
net.core.default_qdisc=fq_pie
net.ipv4.tcp_congestion_control=bbr
EOF
install -m 0644 "$scratch/99-shtools-bbr.conf" "$sysctl_file"
for file in /etc/sysctl.d/*.conf; do
    [[ -f $file ]] || continue
    base=$(basename "$file")
    [[ $base > 99-shtools-bbr.conf ]] || continue
    if sed '/^[[:space:]]*#/d' "$file" | grep -Eq '^[[:space:]]*(net\.core\.default_qdisc|net\.ipv4\.tcp_congestion_control)[[:space:]]*='; then
        printf '提示：检测到更高优先级的 sysctl 配置 %s 设置了 qdisc 或拥塞控制参数，可能会覆盖 %s，请人工核对。\n' "$file" "$sysctl_file"
    fi
done
if ! sysctl --system; then
    printf '提示：当前内核尚未应用全部参数，重启切换内核后生效。\n'
fi

printf '安装完成：已安装 %s（%s），当前运行内核为 %s。\n' "$package" "$candidate" "$(uname -r)"
if [[ $auto_reboot -eq 1 ]]; then
    printf '已指定 --reboot，正在执行重启...\n'
    systemctl reboot
else
    printf '提示：请手动重启服务器（systemctl reboot）以切换至 XanMod 内核并使 BBRv3 生效。\n'
fi
