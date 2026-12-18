#!/usr/bin/env python3
"""在隔离目录中替换全部外部安装命令；不连接服务器、不修改系统。"""
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'mysql-install-tests'
SCRATCH.mkdir(parents=True, exist_ok=True)

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['MYSQL_TEST_ROOT'])
scenario = os.environ['MYSQL_TEST_SCENARIO']
channel = os.environ['MYSQL_TEST_CHANNEL']

if channel == 'innovation':
    upstream = '9.2.0'
    version = '9.2.0-1ubuntu24.04' if scenario.startswith('ubuntu') else '9.2.0-1debian13'
else:
    upstream = '8.4.4'
    version = '8.4.4-1ubuntu24.04' if scenario.startswith('ubuntu') else '8.4.4-1debian13'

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
    if 'mariadb-server*' in args:
        if scenario == 'conflict-mariadb':
            print('mariadb-server installed 1:11.4.4-1')
        elif scenario == 'conflict-mysql-80':
            print('mysql-community-server installed 8.0.41-1debian13')
        elif scenario == 'conflict-mysql-84-for-innovation':
            print('mysql-community-server installed 8.4.4-1debian13')
        elif scenario in ('repeat', 'downgrade'):
            print(f'mysql-community-server installed {version}')
    elif (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        pkg = args[-1]
        if scenario == 'wrong-installed' and pkg == 'mysql-community-server':
            ver = '8.4.1-1debian13'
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
    if scenario == 'none':
        cand = '(none)'
    elif scenario == 'empty':
        cand = ''
    elif scenario == 'alpha':
        cand = '8.4.5~alpha1-1debian13'
    elif scenario == 'beta':
        cand = '8.4.5-beta1-1debian13'
    elif scenario == 'rc':
        cand = '9.2.0~rc1-1debian13'
    elif scenario == 'wrong-channel':
        cand = '9.2.0-1debian13' if channel == '8.4' else '8.4.4-1debian13'
    elif scenario == 'version-mismatch' and pkg == 'mysql-community-client':
        cand = '8.4.3-1debian13' if channel == '8.4' else '9.1.0-1debian13'
    print(f'{pkg}:')
    print('  Installed: (none)')
    print(f'  Candidate: {cand}')
    if scenario == 'large':
        for _ in range(10000):
            print('  additional repository metadata line')
elif name == 'apt-get':
    isolated = any('sourceparts=-' in a for a in args)
    if 'update' in args:
        if scenario == 'update-failed' and not isolated:
            sys.exit(100)
        if scenario == 'source-failed' and isolated:
            sys.exit(100)
    elif 'download' in args:
        assert isolated
        if scenario == 'download-failed':
            sys.exit(100)
        pkgs = ['mysql-community-server', 'mysql-community-client']
        if scenario == 'missing-archive':
            pkgs = pkgs[:1]
        for pkg in pkgs:
            Path(f'{pkg}_mock.deb').write_text('mock deb')
    elif 'install' in args and any(a.endswith('.deb') for a in args):
        assert '--no-remove' in args
        assert os.environ.get('DEBIAN_FRONTEND') == 'noninteractive'
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'systemctl':
    if scenario == 'service-failed' and 'enable' in args:
        sys.exit(1)
elif name == 'mysqld':
    ver = '8.0.41' if scenario == 'wrong-runtime' else upstream
    print(f'/usr/sbin/mysqld  Ver {ver} for Linux on x86_64 (MySQL Community Server - GPL)')
else:
    raise RuntimeError(name)
'''


def prepare(root, scenario, channel='8.4'):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'curl', 'gpg', 'apt-cache',
                 'apt-get', 'systemctl', 'mysqld'):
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
        (root / 'etc/apt/sources.list.d/mysql.list').write_text('custom mysql source\n')
    if scenario == 'duplicate-source':
        (root / 'etc/apt/sources.list.d/other.sources').write_text('URIs: https://repo.mysql.com/apt/debian\n')
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
               MYSQL_TEST_ROOT=str(root), MYSQL_TEST_SCENARIO=scenario,
               MYSQL_TEST_CHANNEL=channel)
    env.pop('MYSQL_VERSION', None)
    return env


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('/usr/sbin/mysqld', str(root / 'bin/mysqld'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$MYSQL_TEST_ROOT/scratch.XXXXXX")')


def run_with_pty(cmd, env, user_input):
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True)
        os.close(slave)
        slave = -1
        os.write(master, user_input.encode())
        chunks = []
        while True:
            ready, _, _ = select.select([master], [], [], 5.0)
            if not ready:
                break
            try:
                data = os.read(master, 4096)
            except OSError:
                break
            if not data:
                break
            chunks.append(data)
        proc.wait(timeout=10)
        return proc.returncode, b''.join(chunks).decode(errors='replace')
    finally:
        if slave != -1:
            os.close(slave)
        os.close(master)


source = (ROOT / 'basic/mysql.sh').read_text()
scenarios = [
    'debian', 'ubuntu24', 'ubuntu26', 'ubuntu-codename', 'arm64', 'repeat', 'large',
    'old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux', 'non-root',
    'no-systemd', 'conflict-mariadb', 'conflict-mysql-80', 'custom-source',
    'duplicate-source', 'update-failed', 'key-failed', 'gpg-failed', 'source-failed',
    'cache-failed', 'none', 'empty', 'alpha', 'beta', 'rc', 'wrong-channel',
    'downgrade', 'version-mismatch', 'download-failed', 'missing-archive',
    'install-failed', 'wrong-installed', 'service-failed', 'wrong-runtime',
]
successes = set(scenarios[:7])
total = 0

for scenario in scenarios:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, scenario, '8.4')
        script = root / 'mysql.sh'
        script.write_text(adapt(source, root, scenario))
        result = subprocess.run(['bash', str(script), '8.4'], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == (scenario in successes), (scenario, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        assert not any('upgrade' in c or c[0] == 'apt-mark' for c in calls)
        if scenario in successes:
            config = (root / 'etc/apt/sources.list.d/mysql.list').read_text()
            assert 'https://repo.mysql.com/apt/' in config and config.endswith(' mysql-8.4-lts\n'), config
            if scenario == 'ubuntu-codename':
                assert ' noble mysql-8.4-lts' in config
            if scenario == 'arm64':
                assert 'arch=arm64' in config
            assert ['systemctl', 'enable', '--now', 'mysql'] in calls
            assert ['mysqld', '--version'] in calls
            if scenario == 'repeat':
                assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '跳过下载与安装' in result.stdout
            else:
                assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
            assert '安装完成' in result.stdout
        else:
            assert '安装完成' not in result.stdout
            if scenario not in ('wrong-installed', 'service-failed', 'wrong-runtime'):
                assert not (root / 'installed').exists(), (scenario, calls)
        if scenario in ('old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux',
                        'non-root', 'no-systemd', 'conflict-mariadb', 'conflict-mysql-80',
                        'custom-source', 'duplicate-source'):
            assert not any(c[0] == 'apt-get' for c in calls), (scenario, calls)
        assert not list(root.glob('scratch.*')), scenario
        total += 1
        print(f'PASS mysql 8.4: {scenario}')

for scenario in ('debian', 'ubuntu24', 'repeat', 'conflict-mysql-84-for-innovation', 'wrong-channel'):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, scenario, 'innovation')
        script = root / 'mysql.sh'
        script.write_text(adapt(source, root, scenario))
        result = subprocess.run(['bash', str(script), 'innovation'], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        expected_ok = scenario in ('debian', 'ubuntu24', 'repeat')
        assert (result.returncode == 0) == expected_ok, (scenario, result.stdout, result.stderr)
        if expected_ok:
            calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
            config = (root / 'etc/apt/sources.list.d/mysql.list').read_text()
            assert config.endswith(' mysql-innovation\n'), config
            assert '9.2.0' in result.stdout
            if scenario == 'repeat':
                assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '跳过下载与安装' in result.stdout
            else:
                assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
        else:
            assert not (root / 'installed').exists()
        assert not list(root.glob('scratch.*')), scenario
        total += 1
        print(f'PASS mysql innovation: {scenario}')

cli_cases = [
    ('non-interactive-default', [], {}, 'innovation', True),
    ('flag-space', ['--version', 'innovation'], {}, 'innovation', True),
    ('flag-equals', ['--version=8.4'], {}, '8.4', True),
    ('env-only', [], {'MYSQL_VERSION': 'innovation'}, 'innovation', True),
    ('cli-overrides-env', ['8.4'], {'MYSQL_VERSION': 'innovation'}, '8.4', True),
    ('help', ['--help'], {}, '8.4', True),
    ('invalid-version', ['8.0'], {}, '8.4', False),
    ('invalid-env', [], {'MYSQL_VERSION': '5.7'}, '8.4', False),
    ('unknown-flag', ['--foo'], {}, '8.4', False),
    ('extra-arg', ['8.4', 'innovation'], {}, '8.4', False),
    ('missing-flag-val', ['--version'], {}, '8.4', False),
]
for name, argv, extra_env, channel, expected_ok in cli_cases:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, 'debian', channel)
        env.update(extra_env)
        script = root / 'mysql.sh'
        script.write_text(adapt(source, root, 'debian'))
        result = subprocess.run(['bash', str(script)] + argv, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == expected_ok, (name, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if name == 'help':
            assert '用法' in result.stdout and not calls
        elif expected_ok:
            config = (root / 'etc/apt/sources.list.d/mysql.list').read_text()
            expected_comp = 'mysql-8.4-lts' if channel == '8.4' else 'mysql-innovation'
            assert config.endswith(f' {expected_comp}\n'), config
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS mysql cli: {name}')

for name, user_input, channel, expected_ok in [
    ('tty-enter-default', '\n', 'innovation', True),
    ('tty-select-8.4', '8.4\n', '8.4', True),
    ('tty-invalid', '8.0\n', 'innovation', False),
]:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, 'debian', channel)
        script = root / 'mysql.sh'
        script.write_text(adapt(source, root, 'debian'))
        code, output = run_with_pty(['bash', str(script)], env, user_input)
        assert (code == 0) == expected_ok, (name, code, output)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if expected_ok:
            config = (root / 'etc/apt/sources.list.d/mysql.list').read_text()
            expected_comp = 'mysql-8.4-lts' if channel == '8.4' else 'mysql-innovation'
            assert config.endswith(f' {expected_comp}\n'), config
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS mysql interactive: {name}')

print(f'{total} 个隔离模拟场景通过；未进行 Linux 实机安装。')
