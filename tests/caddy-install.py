#!/usr/bin/env python3
"""隔离模拟 basic/caddy.sh 全流程与同版本跳过下载，不访问网络、不安装软件、不修改系统。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'caddy-install-tests'

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
assert not any(a.endswith('parts=-') for a in args), args
root = Path(os.environ['CADDY_TEST_ROOT'])
scenario = os.environ['CADDY_TEST_SCENARIO']
candidate = '2.11.4'

with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

if name == 'uname':
    print('Darwin' if scenario == 'no-linux' else 'Linux')
elif name == 'dpkg':
    if '--print-architecture' in args:
        print('arm64' if scenario == 'arm64' else 'amd64')
    elif '--compare-versions' in args:
        sys.exit(0 if scenario == 'downgrade' else 1)
elif name == 'dpkg-query':
    has_status = any('db:Status-Status' in a for a in args)
    if 'nginx' in args:
        if scenario == 'conflict-nginx':
            print('nginx installed')
            sys.exit(0)
        sys.exit(1)
    if (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        ver = '2.9.0' if scenario == 'wrong-installed' else candidate
        print(f'installed {ver}' if has_status else ver)
    else:
        sys.exit(1)
elif name == 'curl':
    if scenario == 'key-failed':
        sys.exit(22)
    out = Path(args[args.index('-o') + 1])
    if any('debian.deb.txt' in a for a in args):
        out.write_text('deb [signed-by=/usr/share/keyrings/caddy-stable-archive-keyring.gpg] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main\n')
    else:
        out.write_text('-----BEGIN PGP PUBLIC KEY BLOCK-----\nmock\n')
elif name == 'gpg':
    if scenario == 'gpg-failed':
        sys.exit(2)
    Path(args[args.index('-o') + 1]).write_bytes(b'mock-keyring')
elif name == 'apt-cache':
    if scenario == 'cache-failed':
        sys.exit(100)
    cand = '(none)' if scenario == 'none' else candidate
    print('caddy:')
    print('  Installed: (none)')
    print(f'  Candidate: {cand}')
elif name == 'apt-get':
    isolated = any(a.startswith('Dir::Etc::sourceparts=') and a.endswith('/empty') for a in args)
    if 'update' in args:
        if scenario == 'source-failed' and isolated:
            sys.exit(100)
    elif 'download' in args:
        assert Path.cwd().name == 'debs', Path.cwd()
        assert isolated
        if scenario == 'download-failed':
            sys.exit(100)
        Path(f'caddy_{candidate}_amd64.deb').write_text('mock deb')
    elif 'install' in args and any(a.endswith('.deb') for a in args):
        assert '--no-remove' in args
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'systemctl':
    if scenario == 'service-failed' and 'enable' in args:
        sys.exit(1)
elif name == 'caddy':
    if 'version' in args:
        print(f'v{candidate} h1:mock')
else:
    raise RuntimeError((name, args))
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'curl', 'gpg', 'apt-cache',
                 'apt-get', 'systemctl', 'caddy'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    (root / 'etc/caddy').mkdir(parents=True)
    (root / 'etc/caddy/Caddyfile').write_text(':80 {\n}\n')
    distro, version = 'debian', '13'
    if scenario == 'ubuntu24':
        distro, version = 'ubuntu', '24.04'
    elif scenario == 'old-debian':
        version = '12'
    (root / 'etc/os-release').write_text(
        f'ID={distro}\nVERSION_ID={version}\nPRETTY_NAME="Mock {distro} {version}"\n'
    )
    if scenario != 'no-systemd':
        (root / 'run/systemd/system').mkdir(parents=True)
    if scenario == 'duplicate-source':
        (root / 'etc/apt/sources.list.d/other-caddy.list').write_text(
            'deb https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main\n'
        )
    if scenario == 'custom-source':
        (root / 'etc/apt/sources.list.d/caddy-stable.list').write_text(
            'deb https://dl.cloudsmith.io/public/caddy/testing/deb/debian any-version main\n'
        )
    return dict(
        os.environ,
        PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
        CADDY_TEST_ROOT=str(root),
        CADDY_TEST_SCENARIO=scenario,
    )


def adapt(text, root, scenario):
    text = text.replace('-o _apt -g root ', '')
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('/usr/bin/caddy', str(root / 'bin/caddy'))
    text = text.replace('/var/run/reboot-required', str(root / 'var/run/reboot-required'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$CADDY_TEST_ROOT/scratch.XXXXXX")')


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/caddy.sh').read_text()
    assert 'install -d -m 0755 -o _apt -g root "$scratch/debs"' in source
    scenarios = [
        'debian', 'ubuntu24', 'repeat',
        'no-linux', 'old-debian', 'non-root', 'no-systemd', 'argument',
        'conflict-nginx', 'duplicate-source', 'custom-source',
        'key-failed', 'gpg-failed', 'source-failed', 'cache-failed', 'none',
        'downgrade', 'download-failed', 'install-failed', 'wrong-installed', 'service-failed',
    ]
    successes = {'debian', 'ubuntu24', 'repeat'}
    try:
        for scenario in scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                script = root / 'caddy.sh'
                script.write_text(adapt(source, root, scenario))
                argv = ['extra'] if scenario == 'argument' else []
                result = subprocess.run(
                    ['bash', str(script)] + argv,
                    env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                )
                assert (result.returncode == 0) == (scenario in successes), (scenario, result.stdout, result.stderr)
                calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
                assert not any('upgrade' in c for c in calls), (scenario, calls)
                if scenario in successes:
                    assert ['systemctl', 'enable', '--now', 'caddy'] in calls
                    if scenario == 'repeat':
                        assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                        assert '跳过下载与安装' in result.stdout
                    else:
                        assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                    assert '安装完成' in result.stdout
                else:
                    assert '安装完成' not in result.stdout
                    if scenario == 'conflict-nginx':
                        assert '冲突 Web 服务包 nginx' in result.stderr
                        assert not any(c[0] in ('apt-get', 'curl') for c in calls), calls
                    elif scenario == 'duplicate-source':
                        assert '已有另一份 Caddy 源' in result.stderr
                        assert not any(c[0] in ('apt-get', 'curl') for c in calls), calls
                    elif scenario == 'custom-source':
                        assert '已有不同的' in result.stderr
                        assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert not list(root.glob('scratch.*')), scenario
                print(f'PASS caddy: {scenario}')
        print(f'{len(scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
