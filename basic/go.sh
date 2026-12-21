#!/usr/bin/env bash
# 官方安装依据：https://go.dev/doc/install
# 从 go.dev 官方下载最新稳定版预编译 Go，校验官方 SHA256 并安装到 /usr/local/go。
set -Eeuo pipefail
export LC_ALL=C
umask 022

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
trap 'printf "安装失败（第 %s 行）。已完成的修改不会自动回滚，请检查上方错误。\n" "$LINENO" >&2' ERR

usage() {
    cat <<'EOF'
用法：
  sudo bash ./go.sh
  bash ./go.sh --help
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
command -v dpkg >/dev/null || fail '未找到 dpkg。'
command -v sha256sum >/dev/null || fail '未找到 sha256sum。'

arch=$(dpkg --print-architecture)
case "$arch" in
    amd64|arm64) ;;
    *) fail "不支持的系统架构：$arch；仅支持 amd64 与 arm64。" ;;
esac

readonly go_root=/usr/local/go
readonly bin_dir=/usr/local/bin
for name in go gofmt; do
    [[ ! -d $bin_dir/$name ]] || fail "$bin_dir/$name 是目录，不能替换。"
done
apt_go_status=$(dpkg-query -W -f='${db:Status-Status}\n' golang-go 2>/dev/null || true)
if [[ $apt_go_status == installed ]]; then
    printf '提示：检测到系统已通过 APT 安装 golang-go（/usr/bin/go），请确保 PATH 中 %s 优先级高于 /usr/bin，避免混用两套 Go 版本。\n' "$bin_dir"
fi

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
# go 命令默认写遥测计数并派生异步子进程（退出后仍可能写回已删目录）；
# 在临时配置目录预置 mode=off（等同 go telemetry off），不在 HOME 或 /tmp 留下文件。
export XDG_CONFIG_HOME="$scratch/config"
install -d -m 0755 "$XDG_CONFIG_HOME/go/telemetry"
printf 'off' > "$XDG_CONFIG_HOME/go/telemetry/mode"

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o DPkg::Lock::Timeout=300 -o Acquire::Retries=3
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
printf '01 系统：%s（%s）。更新索引并安装下载依赖（不执行全系统 upgrade）。\n' \
    "${PRETTY_NAME:-$ID $VERSION_ID}" "$arch"
apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
apt-get "${apt_options[@]}" --no-remove -y install ca-certificates curl tar jq
apt-get "${apt_options[@]}" clean

printf '02 查询 go.dev 官方最新稳定版本。\n'
curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 60 \
    'https://go.dev/dl/?mode=json' -o "$scratch/releases.json"

meta=$(jq -r --arg arch "$arch" '
    [ .[] | select(.stable == true and (.version | test("^go[0-9]+\\.[0-9]+(\\.[0-9]+)?$"))) ][0] as $rel
    | ($rel.files // [])
    | map(select(.os == "linux" and .arch == $arch and .kind == "archive"))[0] as $file
    | if ($rel != null and $file != null) then "\($rel.version)\t\($file.filename)\t\($file.sha256)" else empty end
' "$scratch/releases.json")
[[ -n $meta ]] || fail "未从 go.dev 官方目录找到 linux/$arch 的最新稳定版。"

IFS=$'\t' read -r candidate filename expected_sha <<< "$meta"
[[ $candidate =~ ^go[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || fail "官方版本号格式异常：$candidate"
[[ $filename =~ ^go[0-9]+\.[0-9]+(\.[0-9]+)?\.linux-(amd64|arm64)\.tar\.gz$ ]] || fail "官方包文件名异常：$filename"
[[ $expected_sha =~ ^[0-9a-fA-F]{64}$ ]] || fail "官方 SHA256 校验值异常：$expected_sha"
printf '  官方最新稳定版：%s（%s）\n' "$candidate" "$filename"

installed=''
if [[ -x $go_root/bin/go ]]; then
    installed=$("$go_root/bin/go" version | awk '{print $3}')
fi

if [[ -n $installed ]]; then
    if [[ $installed == "$candidate" ]]; then
        install -d -m 0755 "$bin_dir"
        ln -sf -- "$go_root/bin/go" "$bin_dir/go"
        ln -sf -- "$go_root/bin/gofmt" "$bin_dir/gofmt"
        printf '已是官方最新稳定版 %s，跳过下载与安装。\n' "$installed"
        exit 0
    fi
    if [[ $installed =~ ^go[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] \
        && dpkg --compare-versions "${installed#go}" gt "${candidate#go}"; then
        fail "已安装版本 $installed 高于官方最新稳定版 $candidate，不自动降级。"
    fi
fi

printf '03 下载并校验 %s。\n' "$filename"
download_go() {
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 20 --max-time 600 \
        "$@" "https://go.dev/dl/${filename}" -o "$scratch/$filename"
}
# 部分网段的 dl.google.com IPv6 地址对 /go/ 返回 404（--retry 不重试 404），
# 因此优先走 IPv4；IPv4 失败（如纯 IPv6 机器）再用默认线路重试一次。
if ! download_go -4; then
    printf '  IPv4 下载失败，改用默认线路重试。\n' >&2
    rm -f -- "$scratch/$filename"
    download_go || fail "下载 $filename 失败（IPv4 与默认线路均未成功）。"
fi
printf '%s  %s\n' "$expected_sha" "$scratch/$filename" | sha256sum -c -

printf '04 解压安装至 %s 并更新 %s 入口。\n' "$go_root" "$bin_dir"
mkdir -p "$scratch/extract"
tar -C "$scratch/extract" -xzf "$scratch/$filename"
[[ -x $scratch/extract/go/bin/go && -x $scratch/extract/go/bin/gofmt ]] \
    || fail '解压后的压缩包缺少 go 或 gofmt 可执行文件。'

actual_extracted=$("$scratch/extract/go/bin/go" version | awk '{print $3}')
[[ $actual_extracted == "$candidate" ]] \
    || fail "解压版本 ${actual_extracted:-未知} 与官方目标版本 $candidate 不一致。"

install -d -m 0755 "$(dirname "$go_root")" "$bin_dir"
rm -rf -- "$go_root"
mv -- "$scratch/extract/go" "$go_root"
ln -sf -- "$go_root/bin/go" "$bin_dir/go"
ln -sf -- "$go_root/bin/gofmt" "$bin_dir/gofmt"

actual_installed=$("$bin_dir/go" version)
printf '安装完成：%s\n' "$actual_installed"
printf '安装目录：%s\n命令入口：%s/go、%s/gofmt\n' "$go_root" "$bin_dir" "$bin_dir"
