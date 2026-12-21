#!/usr/bin/env python3
"""在隔离目录中替换全部外部安装命令；不连接服务器、不修改系统。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'redis-install-tests'
SCRATCH.mkdir(parents=True, exist_ok=True)
MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
assert not any(a.endswith('parts=-') for a in args), args
root = Path(os.environ['REDIS_TEST_ROOT'])
scenario = os.environ['REDIS_TEST_SCENARIO']
version = '6:8.0.2-1rl1~trixie1'
if scenario.startswith('ubuntu'):
    version = '6:8.0.2-1rl1~noble1'
upstream = '8.0.2'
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
    if 'valkey-server' in args:
        if scenario == 'conflict-valkey':
            print('valkey-server installed')
        elif scenario == 'conflict-stack':
            print('redis-stack-server installed')
    elif (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        pkg = args[-1]
        if scenario == 'wrong-installed' and pkg == 'redis-server':
            ver = '6:7.4.0-1rl1~trixie1'
        else:
            ver = version
        print(f'installed {ver}' if has_status else ver)
    else:
        sys.exit(1)
elif name == 'curl':
    if scenario == 'key-failed':
        sys.exit(22)
    out = args[args.index('-o') + 1]
    Path(out).write_text('-----BEGIN PGP PUBLIC KEY BLOCK-----\nmock\n')
elif name == 'gpg':
    if scenario == 'gpg-failed':
        sys.exit(2)
    out = args[args.index('-o') + 1]
    Path(out).write_bytes(b'mock-keyring')
elif name == 'apt-cache':
    if scenario == 'cache-failed':
        sys.exit(100)
    pkg = args[-1]
    cand = version
    if scenario == 'none': cand = '(none)'
    elif scenario == 'empty': cand = ''
    elif scenario == 'beta': cand = '6:8.0.0~beta1-1rl1~trixie1'
    elif scenario == 'rc': cand = '6:8.0.0-RC1-1rl1~trixie1'
    elif scenario == 'milestone': cand = '6:8.0.0-M01-1rl1~trixie1'
    elif scenario == 'version-mismatch' and pkg == 'redis-tools':
        cand = '6:8.0.1-1rl1~trixie1'
    print(f'{pkg}:')
    print('  Installed: (none)')
    print(f'  Candidate: {cand}')
    if scenario == 'large':
        for i in range(10000):
            print('  additional repository metadata line')
elif name == 'apt-get':
    isolated = any(a.startswith('Dir::Etc::sourceparts=') and a.endswith('/empty') for a in args)
    if 'update' in args:
        if scenario == 'update-failed' and not isolated:
            sys.exit(100)
        if scenario == 'source-failed' and isolated:
            sys.exit(100)
    elif 'download' in args:
        assert Path.cwd().name == 'debs', Path.cwd()
        assert isolated
        if scenario == 'download-failed':
            sys.exit(100)
        pkgs = ['redis', 'redis-server', 'redis-tools']
        if scenario == 'missing-archive':
            pkgs = pkgs[:2]
        for pkg in pkgs:
            Path(f'{pkg}_mock.deb').write_text('mock deb')
    elif 'install' in args and any(a.endswith('.deb') for a in args):
        assert '--no-remove' in args
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'systemctl':
    if scenario == 'service-failed' and 'enable' in args:
        sys.exit(1)
elif name == 'redis-cli':
    if args == ['ping']:
        print('NOAUTH Authentication required.' if scenario == 'ping-failed' else 'PONG')
    elif args == ['INFO', 'server']:
        ver = '7.4.8' if scenario == 'wrong-runtime' else upstream
        print(f'# Server\r\nredis_version:{ver}\r\nredis_mode:standalone\r\n')
    else:
        raise RuntimeError(args)
elif name == 'redis-server':
    print(f'Redis server v={upstream} sha=00000000:0 malloc=jemalloc-5.3.0 bits=64')
else:
    raise RuntimeError(name)
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'curl', 'gpg', 'apt-cache',
                 'apt-get', 'systemctl', 'redis-cli', 'redis-server'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    distro, version, codename = 'debian', '13', 'trixie'
    if scenario.startswith('ubuntu') or scenario == 'old-ubuntu':
        distro, version, codename = 'ubuntu', '24.04', 'noble'
    if scenario == 'ubuntu26':
        version, codename = '26.04', 'resolute'
    if scenario == 'old-debian':
        version = '12'
    if scenario == 'old-ubuntu':
        version = '22.04'
    if scenario == 'other-os':
        distro = 'fedora'
    if scenario == 'bad-codename':
        codename = ''
    os_release = f'ID={distro}\nVERSION_ID={version}\nVERSION_CODENAME={codename}\nPRETTY_NAME=Mock\n'
    if scenario == 'ubuntu-codename':
        os_release += 'UBUNTU_CODENAME=noble\n'
        os_release = os_release.replace('VERSION_CODENAME=noble', 'VERSION_CODENAME=derivative')
    (root / 'etc/os-release').write_text(os_release)
    if scenario != 'no-systemd':
        (root / 'run/systemd/system').mkdir(parents=True)
    if scenario == 'custom-source':
        (root / 'etc/apt/sources.list.d/redis.list').write_text('custom redis source\n')
    if scenario == 'duplicate-source':
        (root / 'etc/apt/sources.list.d/other.sources').write_text('URIs: https://packages.redis.io/deb\n')
    return dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
                REDIS_TEST_ROOT=str(root), REDIS_TEST_SCENARIO=scenario)


def adapt(text, root, scenario):
    text = text.replace('-o _apt -g root ', '')
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('/usr/bin/redis-cli', str(root / 'bin/redis-cli'))
    text = text.replace('/usr/bin/redis-server', str(root / 'bin/redis-server'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$REDIS_TEST_ROOT/scratch.XXXXXX")')


source = (ROOT / 'basic/redis.sh').read_text()
assert 'install -d -m 0755 -o _apt -g root "$scratch/debs"' in source
scenarios = [
    'debian', 'ubuntu24', 'ubuntu26', 'ubuntu-codename', 'arm64', 'repeat', 'large',
    'old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux', 'non-root',
    'no-systemd', 'argument', 'conflict-valkey', 'conflict-stack', 'custom-source',
    'duplicate-source', 'update-failed', 'key-failed', 'gpg-failed', 'source-failed',
    'cache-failed', 'none', 'empty', 'beta', 'rc', 'milestone', 'downgrade',
    'version-mismatch', 'download-failed', 'missing-archive', 'install-failed',
    'wrong-installed', 'service-failed', 'ping-failed', 'wrong-runtime',
]
successes = set(scenarios[:7])

for scenario in scenarios:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, scenario)
        script = root / 'redis.sh'
        script.write_text(adapt(source, root, scenario))
        argv = ['extra'] if scenario == 'argument' else []
        result = subprocess.run(['bash', str(script)] + argv, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == (scenario in successes), (scenario, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        assert not any('upgrade' in c or c[0] == 'apt-mark' for c in calls)
        if scenario in successes:
            config = (root / 'etc/apt/sources.list.d/redis.list').read_text()
            assert 'https://packages.redis.io/deb ' in config and config.endswith(' main\n'), config
            if scenario == 'ubuntu-codename':
                assert ' noble main' in config
            if scenario == 'arm64':
                assert 'arch=arm64' in config
            assert ['systemctl', 'enable', '--now', 'redis-server'] in calls
            assert ['redis-cli', 'ping'] in calls
            assert ['redis-cli', 'INFO', 'server'] in calls
            if scenario == 'repeat':
                assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '跳过下载与安装' in result.stdout
            else:
                assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
            assert '安装完成' in result.stdout
        else:
            assert '安装完成' not in result.stdout
            if scenario not in ('wrong-installed', 'service-failed', 'ping-failed', 'wrong-runtime'):
                assert not (root / 'installed').exists(), (scenario, calls)
        if scenario in ('old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux',
                        'non-root', 'no-systemd', 'argument', 'conflict-valkey', 'conflict-stack',
                        'custom-source', 'duplicate-source'):
            assert not any(c[0] == 'apt-get' for c in calls), (scenario, calls)
        assert not list(root.glob('scratch.*')), scenario
        print(f'PASS redis: {scenario}')

print(f'{len(scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
