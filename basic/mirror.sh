#!/usr/bin/env bash
# 更换 Debian 13+ / Ubuntu 24+ 系统基础 APT 源为标准 DEB822 格式；
# 仅管理系统基础源，不改动 Docker / PGDG / Caddy / Redis 等第三方源；
# 自动备份并在 apt-get update 失败时自动回滚。
set -Eeuo pipefail
export LC_ALL=C

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "换源失败（第 %s 行）。请检查上方输出。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./mirror.sh [official|tuna|ustc|aliyun|tencent]
  sudo bash ./mirror.sh --mirror <official|tuna|ustc|aliyun|tencent>
  sudo APT_MIRROR=<mirror> bash ./mirror.sh
  sudo bash ./mirror.sh              # 交互终端提示选择（回车默认 official），非交互默认 official

可选源：
  official  Debian / Ubuntu 官方原版源（海外服务器首选，默认）
  tuna      清华大学开源软件镜像站（仅建议国内服务器）
  ustc      中科大开源软件镜像站（仅建议国内服务器）
  aliyun    阿里云镜像站（仅建议国内服务器）
  tencent   腾讯云镜像站（仅建议国内服务器）
EOF
}

validate_mirror() {
    case "$1" in
        official|tuna|ustc|aliyun|tencent) return 0 ;;
        *) fail "不支持的镜像源：${1:-空}；仅支持 official、tuna、ustc、aliyun、tencent。" ;;
    esac
}

cli_mirror=''
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --mirror)
            [[ $# -ge 2 ]] || fail '--mirror 需要指定源名称（official/tuna/ustc/aliyun/tencent）。'
            [[ -z $cli_mirror ]] || fail '镜像源只能指定一次。'
            cli_mirror=$2
            shift 2
            ;;
        --mirror=*)
            [[ -z $cli_mirror ]] || fail '镜像源只能指定一次。'
            cli_mirror=${1#*=}
            shift
            ;;
        -*)
            fail "未知参数：$1"
            ;;
        *)
            [[ -z $cli_mirror ]] || fail '本脚本只接受一个镜像源参数。'
            cli_mirror=$1
            shift
            ;;
    esac
done

MIRROR=${cli_mirror:-${APT_MIRROR:-}}
if [[ -n $MIRROR ]]; then
    validate_mirror "$MIRROR"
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
command -v apt-get >/dev/null || fail '未找到 APT。'
command -v dpkg >/dev/null || fail '未找到 dpkg。'

if [[ -z $MIRROR ]]; then
    if [[ -t 0 ]]; then
        printf '请选择系统 APT 源（official / tuna / ustc / aliyun / tencent，回车默认 official）：'
        IFS= read -r choice || fail '未读取到镜像源选择。'
        MIRROR=${choice:-official}
        validate_mirror "$MIRROR"
    else
        MIRROR=official
    fi
fi
readonly MIRROR

arch=$(dpkg --print-architecture)
is_x86=0
case "$arch" in
    amd64|i386) is_x86=1 ;;
esac

case "$MIRROR" in
    official)
        mirror_label='官方原版源'
        if [[ $ID == debian ]]; then
            main_uri='https://deb.debian.org/debian'
            sec_uri='https://deb.debian.org/debian-security'
        elif [[ $is_x86 -eq 1 ]]; then
            main_uri='http://archive.ubuntu.com/ubuntu'
            sec_uri='http://security.ubuntu.com/ubuntu'
        else
            main_uri='http://ports.ubuntu.com/ubuntu-ports'
            sec_uri='http://ports.ubuntu.com/ubuntu-ports'
        fi
        ;;
    tuna)
        mirror_label='清华大学镜像站（国内）'
        base='https://mirrors.tuna.tsinghua.edu.cn'
        ;;
    ustc)
        mirror_label='中科大镜像站（国内）'
        base='https://mirrors.ustc.edu.cn'
        ;;
    aliyun)
        mirror_label='阿里云镜像站（国内）'
        base='https://mirrors.aliyun.com'
        ;;
    tencent)
        mirror_label='腾讯云镜像站（国内）'
        base='https://mirrors.cloud.tencent.com'
        ;;
esac

if [[ $MIRROR != official ]]; then
    if [[ $ID == debian ]]; then
        main_uri="${base}/debian"
        sec_uri="${base}/debian-security"
    elif [[ $is_x86 -eq 1 ]]; then
        main_uri="${base}/ubuntu"
        sec_uri="${base}/ubuntu"
    else
        main_uri="${base}/ubuntu-ports"
        sec_uri="${base}/ubuntu-ports"
    fi
fi

if [[ $ID == debian ]]; then
    target_sources=/etc/apt/sources.list.d/debian.sources
    keyring=/usr/share/keyrings/debian-archive-keyring.gpg
else
    target_sources=/etc/apt/sources.list.d/ubuntu.sources
    keyring=/usr/share/keyrings/ubuntu-archive-keyring.gpg
fi
legacy_list=/etc/apt/sources.list

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

if [[ $ID == debian ]]; then
    cat > "$scratch/system.sources" <<EOF
Types: deb
URIs: ${main_uri}
Suites: ${codename} ${codename}-updates ${codename}-backports
Components: main contrib non-free non-free-firmware
Signed-By: ${keyring}

Types: deb
URIs: ${sec_uri}
Suites: ${codename}-security
Components: main contrib non-free non-free-firmware
Signed-By: ${keyring}
EOF
else
    cat > "$scratch/system.sources" <<EOF
Types: deb
URIs: ${main_uri}
Suites: ${codename} ${codename}-updates ${codename}-backports
Components: main restricted universe multiverse
Signed-By: ${keyring}

Types: deb
URIs: ${sec_uri}
Suites: ${codename}-security
Components: main restricted universe multiverse
Signed-By: ${keyring}
EOF
fi

printf '01 系统：%s（%s）；目标源：%s。\n' "${PRETTY_NAME:-$ID $VERSION_ID}" "$arch" "$mirror_label"
install -d -m 0700 /var/backups/shtools-apt-sources
backup_dir=$(mktemp -d /var/backups/shtools-apt-sources/backup.XXXXXXXX)

had_legacy=0
had_target=0
if [[ -e $legacy_list ]]; then
    had_legacy=1
    cp -a -- "$legacy_list" "$backup_dir/sources.list"
fi
if [[ -e $target_sources ]]; then
    had_target=1
    cp -a -- "$target_sources" "$backup_dir/$(basename "$target_sources")"
fi

rollback() {
    if [[ $had_legacy -eq 1 ]]; then
        cp -a -- "$backup_dir/sources.list" "$legacy_list"
    else
        rm -f -- "$legacy_list"
    fi
    if [[ $had_target -eq 1 ]]; then
        cp -a -- "$backup_dir/$(basename "$target_sources")" "$target_sources"
    else
        rm -f -- "$target_sources"
    fi
}

install -d -m 0755 /etc/apt/sources.list.d
install -m 0644 "$scratch/system.sources" "$target_sources"
printf '# Managed by shtools/basic/mirror.sh; see %s\n' "$target_sources" > "$legacy_list"

printf '02 验证新系统源索引（失败将自动回滚）。\n'
export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3 -o APT::Update::Error-Mode=any)
if ! apt-get "${apt_options[@]}" update; then
    printf '新系统源索引验证失败，正在自动回滚原有配置...\n' >&2
    rollback
    fail "新源 ${mirror_label} 不可用，已恢复原有系统源（备份位于 $backup_dir）。"
fi

printf '换源完成：已切换为 %s（%s）。\n' "$mirror_label" "$main_uri"
printf '配置文件：%s\n备份目录：%s\n' "$target_sources" "$backup_dir"
