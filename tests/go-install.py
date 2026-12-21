#!/usr/bin/env python3
"""隔离模拟 basic/go.sh；不访问网络、不安装软件、不修改系统。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'go-install-tests'

MOCK = r'''#!/usr/bin/env python3
import hashlib, json, os, sys, tarfile
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['GO_TEST_ROOT'])
scenario = os.environ['GO_TEST_SCENARIO']
arch = 'arm64' if scenario == 'arm64' else 'amd64'
ver = 'go1.26.2'
filename = f'{ver}.linux-{arch}.tar.gz'

with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

def build_tarball(path, reported_ver):
    stage = root / 'mock-tar-stage'
    bin_d = stage / 'go' / 'bin'
    bin_d.mkdir(parents=True, exist_ok=True)
    go_bin = bin_d / 'go'
    go_bin.write_text('#!/usr/bin/env bash\necho "${XDG_CONFIG_HOME:-unset} $(cat "$XDG_CONFIG_HOME/go/telemetry/mode" 2>/dev/null)" >> "$GO_TEST_ROOT/go-env"\n'
                      f'echo "go version {reported_ver} linux/{arch}"\n')
    go_bin.chmod(0o755)
    gofmt_bin = bin_d / 'gofmt'
    gofmt_bin.write_text('#!/usr/bin/env bash\nexit 0\n')
    gofmt_bin.chmod(0o755)
    with tarfile.open(path, 'w:gz') as tf:
        tf.add(stage / 'go', arcname='go')

if name == 'uname':
    print('Darwin' if scenario == 'no-linux' else 'Linux')
elif name == 'dpkg':
    if '--print-architecture' in args:
        print('riscv64' if scenario == 'bad-arch' else arch)
    elif '--compare-versions' in args:
        sys.exit(0 if scenario == 'downgrade' else 1)
elif name == 'dpkg-query':
    if 'golang-go' in args and scenario == 'apt-golang-warn':
        print('installed')
        sys.exit(0)
    sys.exit(1)
elif name == 'apt-get':
    if 'update' in args and scenario == 'update-failed':
        sys.exit(100)
    if 'install' in args:
        assert '--no-remove' in args
        if scenario == 'deps-failed':
            sys.exit(100)
elif name == 'curl':
    out = Path(args[args.index('-o') + 1])
    url = next(a for a in args if a.startswith('https://'))
    if 'mode=json' in url:
        if scenario == 'api-failed':
            sys.exit(22)
        tar_path = root / 'expected.tar.gz'
        reported = 'go1.25.0' if scenario == 'wrong-binary-version' else ver
        build_tarball(tar_path, reported)
        sha = hashlib.sha256(tar_path.read_bytes()).hexdigest()
        if scenario == 'bad-sha':
            sha = '0' * 64
        if scenario == 'only-prerelease':
            payload = [{'version': 'go1.27rc1', 'stable': False, 'files': []}]
        elif scenario == 'missing-arch':
            payload = [{'version': ver, 'stable': True, 'files': [{'filename': 'go1.26.2.darwin-arm64.tar.gz', 'os': 'darwin', 'arch': 'arm64', 'kind': 'archive', 'sha256': sha}]}]
        else:
            payload = [{'version': ver, 'stable': True, 'files': [{'filename': filename, 'os': 'linux', 'arch': arch, 'kind': 'archive', 'sha256': sha}]}]
        out.write_text(json.dumps(payload))
    else:
        if scenario == 'download-failed':
            sys.exit(22)
        if scenario == 'ipv4-failed' and '-4' in args:
            sys.exit(7)
        out.write_bytes((root / 'expected.tar.gz').read_bytes())
elif name == 'sha256sum':
    line = sys.stdin.read().strip()
    expected, target = line.split(None, 1)
    actual = hashlib.sha256(Path(target).read_bytes()).hexdigest()
    if actual != expected:
        print(f'{target}: FAILED', file=sys.stderr)
        sys.exit(1)
    print(f'{target}: OK')
else:
    raise RuntimeError((name, args))
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'apt-get', 'curl', 'sha256sum'):
        cmd = bin_dir / name
        cmd.write_text(MOCK)
        cmd.chmod(0o755)
    (root / 'etc').mkdir(parents=True)
    (root / 'usr/local/bin').mkdir(parents=True)

    distro, version = 'debian', '13'
    if scenario.startswith('ubuntu') or scenario == 'old-ubuntu':
        distro, version = 'ubuntu', '24.04'
    if scenario == 'ubuntu26':
        version = '26.04'
    if scenario == 'old-debian':
        version = '12'
    if scenario == 'old-ubuntu':
        version = '22.04'
    if scenario == 'other-os':
        distro = 'fedora'
    (root / 'etc/os-release').write_text(f'ID={distro}\nVERSION_ID={version}\nPRETTY_NAME="Mock {distro} {version}"\n')

    if scenario in ('already-latest', 'upgrade-from-old', 'downgrade'):
        existing_ver = {
            'already-latest': 'go1.26.2',
            'upgrade-from-old': 'go1.25.8',
            'downgrade': 'go1.27.0',
        }[scenario]
        go_bin_dir = root / 'usr/local/go/bin'
        go_bin_dir.mkdir(parents=True)
        go_bin = go_bin_dir / 'go'
        go_bin.write_text('#!/usr/bin/env bash\necho "${XDG_CONFIG_HOME:-unset} $(cat "$XDG_CONFIG_HOME/go/telemetry/mode" 2>/dev/null)" >> "$GO_TEST_ROOT/go-env"\n'
                          f'echo "go version {existing_ver} linux/amd64"\n')
        go_bin.chmod(0o755)
        gofmt = go_bin_dir / 'gofmt'
        gofmt.write_text('#!/usr/bin/env bash\nexit 0\n')
        gofmt.chmod(0o755)

    return dict(
        os.environ,
        PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
        GO_TEST_ROOT=str(root),
        GO_TEST_SCENARIO=scenario,
    )


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('readonly go_root=/usr/local/go', f'readonly go_root={root / "usr/local/go"}')
    text = text.replace('readonly bin_dir=/usr/local/bin', f'readonly bin_dir={root / "usr/local/bin"}')
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$GO_TEST_ROOT/scratch.XXXXXX")')


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/go.sh').read_text()
    scenarios = [
        'debian', 'ubuntu24', 'ubuntu26', 'arm64', 'already-latest', 'upgrade-from-old', 'apt-golang-warn', 'help',
        'ipv4-failed',
        'old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root', 'argument', 'bad-arch',
        'update-failed', 'deps-failed', 'api-failed', 'only-prerelease', 'missing-arch',
        'downgrade', 'download-failed', 'bad-sha', 'wrong-binary-version',
    ]
    successes = set(scenarios[:9])

    try:
        for scenario in scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                script = root / 'go.sh'
                script.write_text(adapt(source, root, scenario))
                argv = ['--help'] if scenario == 'help' else (['extra'] if scenario == 'argument' else [])
                result = subprocess.run(
                    ['bash', str(script)] + argv,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert (result.returncode == 0) == (scenario in successes), (scenario, result.stdout, result.stderr)
                calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
                assert not any('upgrade' in c for c in calls), calls
                downloads = [c for c in calls if c[0] == 'curl' and any(a.endswith('.tar.gz') for a in c)]
                if scenario == 'ipv4-failed':
                    assert len(downloads) == 2 and '-4' in downloads[0] and '-4' not in downloads[1], downloads
                    assert 'IPv4 下载失败，改用默认线路重试' in result.stderr
                elif scenario == 'download-failed':
                    assert len(downloads) == 2 and '-4' in downloads[0] and '-4' not in downloads[1], downloads
                    assert 'IPv4 与默认线路均未成功' in result.stderr
                elif scenario in successes and scenario not in ('help', 'already-latest'):
                    assert len(downloads) == 1 and '-4' in downloads[0], downloads
                    assert '重试' not in result.stderr
                go_env = (root / 'go-env').read_text().splitlines() if (root / 'go-env').exists() else []
                if scenario in successes and scenario != 'help':
                    assert go_env, scenario
                assert all(e.startswith(str(root / 'scratch.')) and e.endswith('/config off') for e in go_env), go_env
                if scenario == 'already-latest':
                    assert '跳过下载与安装' in result.stdout
                    assert not any(c[0] == 'sha256sum' for c in calls)
                elif scenario in successes and scenario != 'help':
                    if scenario == 'apt-golang-warn':
                        assert '检测到系统已通过 APT 安装 golang-go' in result.stdout
                    assert (root / 'usr/local/bin/go').is_symlink()
                    assert (root / 'usr/local/bin/gofmt').is_symlink()
                    assert '安装完成' in result.stdout
                assert not list(root.glob('scratch.*'))
                print(f'PASS go: {scenario}')

        print(f'{len(scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
