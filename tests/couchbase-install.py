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
SCRATCH = ROOT / '.tmp' / 'couchbase-install-tests'
SCRATCH.mkdir(parents=True, exist_ok=True)

MOCK = r'''#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['CB_TEST_ROOT'])
scenario = os.environ['CB_TEST_SCENARIO']
major = os.environ['CB_TEST_MAJOR']

latest_by_major = {
    '8.0': '8.0.1-3800-1',
    '7.6': '7.6.6-6140-1',
}
version = latest_by_major[major]

with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')


def parse_ver(v):
    return [int(x) for x in re.findall(r'\d+', v)]


if name == 'uname':
    print('Darwin' if scenario == 'no-linux' else 'Linux')
elif name == 'dpkg':
    if '--print-architecture' in args:
        print('arm64' if scenario == 'arm64' else 'amd64')
    elif '--compare-versions' in args:
        v1, op, v2 = args[-3], args[-2], args[-1]
        assert op == 'gt'
        if scenario == 'downgrade' and v1 == '8.0.9-9999-1':
            sys.exit(0)
        sys.exit(0 if parse_ver(v1) > parse_ver(v2) else 1)
elif name == 'dpkg-query':
    has_status = any('db:Status-Status' in a for a in args)
    if 'couchbase-server' in args and 'couchbase-server-community' in args:
        if scenario == 'conflict-enterprise':
            print('couchbase-server installed 8.0.1-3800-1')
        elif scenario == 'conflict-other-major':
            other = '7.6.6-6140-1' if major == '8.0' else '8.0.1-3800-1'
            print(f'couchbase-server-community installed {other}')
        elif scenario == 'repeat':
            print(f'couchbase-server-community installed {version}')
        elif scenario == 'downgrade':
            print('couchbase-server-community installed 8.0.9-9999-1')
    elif (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        if scenario == 'wrong-installed':
            ver = '8.0.0-3777-1'
        elif scenario == 'downgrade' and not (root / 'installed').exists():
            ver = '8.0.9-9999-1'
        else:
            ver = version
        print(f'installed {ver}' if has_status else ver)
    else:
        sys.exit(1)
elif name == 'curl':
    if scenario == 'key-failed':
        sys.exit(22)
    out = args[args.index('-o') + 1]
    Path(out).write_bytes(b'mock-couchbase-release-deb')
elif name == 'dpkg-deb':
    sys.stdout.write('mock-tar-stream')
elif name == 'tar':
    sys.stdout.write('-----BEGIN PGP PUBLIC KEY BLOCK-----\nmock\n')
elif name == 'gpg':
    if scenario == 'gpg-failed':
        sys.exit(2)
    out = args[args.index('-o') + 1]
    Path(out).write_bytes(b'mock-keyring')
elif name == 'apt-cache':
    if scenario == 'cache-failed':
        sys.exit(100)
    assert 'madison' in args
    pkg = args[-1]
    if scenario == 'empty':
        sys.exit(0)
    elif scenario == 'only-prerelease':
        candidates = [
            f'{major}.2-alpha1-1',
            f'{major}.2~beta1-1',
            f'{major}.2-rc1-1',
            f'{major}.2-dp1-1',
        ]
    elif scenario == 'wrong-major-only':
        candidates = ['7.6.6-6140-1'] if major == '8.0' else ['8.0.1-3800-1']
    else:
        candidates = [
            '8.0.2-beta1-1',
            '8.0.0-3777-1',
            '8.0.1-3800-1',
            '7.6.7-dp1-1',
            '7.6.5-6100-1',
            '7.6.6-6140-1',
        ]
    for cand in candidates:
        print(f' {pkg} | {cand} | https://packages.couchbase.com/releases/couchbase-server/community/deb trixie/main amd64 Packages')
    if scenario == 'large':
        for i in range(5000):
            print(f' {pkg} | 6.5.{i}-1000-1 | https://packages.couchbase.com/releases/couchbase-server/community/deb trixie/main amd64 Packages')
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
        if scenario != 'missing-archive':
            Path(f'couchbase-server-community_{version}_amd64.deb').write_text('mock deb')
    elif 'install' in args and any(a.endswith('.deb') for a in args):
        assert '--no-remove' in args
        assert os.environ.get('DEBIAN_FRONTEND') == 'noninteractive'
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'systemctl':
    if scenario == 'service-failed' and 'enable' in args:
        sys.exit(1)
else:
    raise RuntimeError(name)
'''


def prepare(root, scenario, major='8.0'):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'dpkg-deb', 'tar', 'curl', 'gpg', 'apt-cache',
                 'apt-get', 'systemctl'):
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
        (root / 'etc/apt/sources.list.d/couchbase.list').write_text('custom couchbase source\n')
    if scenario == 'duplicate-source':
        (root / 'etc/apt/sources.list.d/other.sources').write_text('URIs: https://packages.couchbase.com/releases/couchbase-server/enterprise/deb\n')
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
               CB_TEST_ROOT=str(root), CB_TEST_SCENARIO=scenario,
               CB_TEST_MAJOR=major)
    env.pop('COUCHBASE_VERSION', None)
    return env


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$CB_TEST_ROOT/scratch.XXXXXX")')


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


source = (ROOT / 'basic/couchbase.sh').read_text()
scenarios = [
    'debian', 'ubuntu24', 'ubuntu26', 'ubuntu-codename', 'arm64', 'repeat', 'large',
    'old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux', 'non-root',
    'no-systemd', 'conflict-enterprise', 'conflict-other-major', 'custom-source',
    'duplicate-source', 'update-failed', 'key-failed', 'gpg-failed', 'source-failed',
    'cache-failed', 'empty', 'only-prerelease', 'wrong-major-only', 'downgrade',
    'download-failed', 'missing-archive', 'install-failed', 'wrong-installed',
    'service-failed',
]
successes = set(scenarios[:7])
total = 0

for scenario in scenarios:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, scenario, '8.0')
        script = root / 'couchbase.sh'
        script.write_text(adapt(source, root, scenario))
        result = subprocess.run(['bash', str(script), '8.0'], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == (scenario in successes), (scenario, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        assert not any('upgrade' in c or c[0] == 'apt-mark' for c in calls)
        if scenario in successes:
            config = (root / 'etc/apt/sources.list.d/couchbase.list').read_text()
            assert 'https://packages.couchbase.com/repos/debian linux main\n' in config, config
            if scenario == 'arm64':
                assert 'arch=arm64' in config
            assert ['systemctl', 'enable', '--now', 'couchbase-server'] in calls
            assert '8.0.1-3800-1' in result.stdout
            assert '8091' in result.stdout
            if scenario == 'repeat':
                assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '跳过下载与安装' in result.stdout
            else:
                assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
            assert '安装完成' in result.stdout
        else:
            assert '安装完成' not in result.stdout
            if scenario not in ('wrong-installed', 'service-failed'):
                assert not (root / 'installed').exists(), (scenario, calls)
        if scenario in ('old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux',
                        'non-root', 'no-systemd', 'conflict-enterprise', 'conflict-other-major',
                        'custom-source', 'duplicate-source'):
            assert not any(c[0] == 'apt-get' for c in calls), (scenario, calls)
        assert not list(root.glob('scratch.*')), scenario
        total += 1
        print(f'PASS couchbase 8.0: {scenario}')

for scenario in ('debian', 'ubuntu24', 'repeat', 'conflict-other-major', 'wrong-major-only'):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, scenario, '7.6')
        script = root / 'couchbase.sh'
        script.write_text(adapt(source, root, scenario))
        result = subprocess.run(['bash', str(script), '7.6'], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        expected_ok = scenario in ('debian', 'ubuntu24', 'repeat')
        assert (result.returncode == 0) == expected_ok, (scenario, result.stdout, result.stderr)
        if expected_ok:
            calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
            assert '7.6.6-6140-1' in result.stdout
            assert '8091' in result.stdout
            if scenario == 'repeat':
                assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '跳过下载与安装' in result.stdout
            else:
                assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
        else:
            assert not (root / 'installed').exists()
        assert not list(root.glob('scratch.*')), scenario
        total += 1
        print(f'PASS couchbase 7.6: {scenario}')

cli_cases = [
    ('non-interactive-default', [], {}, '8.0', True),
    ('flag-space', ['--version', '7.6'], {}, '7.6', True),
    ('flag-equals', ['--version=8.0'], {}, '8.0', True),
    ('env-only', [], {'COUCHBASE_VERSION': '7.6'}, '7.6', True),
    ('cli-overrides-env', ['8.0'], {'COUCHBASE_VERSION': '7.6'}, '8.0', True),
    ('help', ['--help'], {}, '8.0', True),
    ('invalid-version', ['7.2'], {}, '8.0', False),
    ('invalid-env', [], {'COUCHBASE_VERSION': '6.6'}, '8.0', False),
    ('unknown-flag', ['--foo'], {}, '8.0', False),
    ('extra-arg', ['8.0', '7.6'], {}, '8.0', False),
    ('missing-flag-val', ['--version'], {}, '8.0', False),
]
for name, argv, extra_env, major, expected_ok in cli_cases:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, 'debian', major)
        env.update(extra_env)
        script = root / 'couchbase.sh'
        script.write_text(adapt(source, root, 'debian'))
        result = subprocess.run(['bash', str(script)] + argv, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == expected_ok, (name, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if name == 'help':
            assert '用法' in result.stdout and not calls
        elif expected_ok:
            expected_ver = '8.0.1-3800-1' if major == '8.0' else '7.6.6-6140-1'
            assert expected_ver in result.stdout
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS couchbase cli: {name}')

for name, user_input, major, expected_ok in [
    ('tty-enter-default', '\n', '8.0', True),
    ('tty-select-7.6', '7.6\n', '7.6', True),
    ('tty-invalid', '7.2\n', '8.0', False),
]:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, 'debian', major)
        script = root / 'couchbase.sh'
        script.write_text(adapt(source, root, 'debian'))
        code, output = run_with_pty(['bash', str(script)], env, user_input)
        assert (code == 0) == expected_ok, (name, code, output)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if expected_ok:
            expected_ver = '8.0.1-3800-1' if major == '8.0' else '7.6.6-6140-1'
            assert expected_ver in output
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS couchbase interactive: {name}')

print(f'{total} 个隔离模拟场景通过；未进行 Linux 实机安装。')
