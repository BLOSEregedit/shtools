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
SCRATCH = ROOT / '.tmp' / 'mongo-install-tests'
SCRATCH.mkdir(parents=True, exist_ok=True)
MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['MONGO_TEST_ROOT'])
major = os.environ['MONGO_TEST_MAJOR']
scenario = os.environ['MONGO_TEST_SCENARIO']
patch = '9' if major == '9.0' else '40'
version = f'{major}.{patch}'
other_major = '8.0' if major == '9.0' else '9.0'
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
    if 'mongodb-org*' in args:
        if scenario == 'other-major':
            print(f'mongodb-org-server installed {other_major}.12')
        elif scenario == 'repeat':
            print(f'mongodb-org installed {version}')
            print(f'mongodb-org-server installed {version}')
    elif (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        pkg = args[-1]
        if scenario == 'wrong-installed' and pkg == 'mongodb-org-server':
            ver = f'{other_major}.1'
        else:
            ver = version
        print(f'installed {ver}' if has_status else ver)
    else:
        sys.exit(1)
elif name in ('curl', 'wget'):
    if scenario in ('key-failed', 'wrapper-download-failed'):
        sys.exit(22)
    out = args[args.index('-o') + 1] if '-o' in args else args[args.index('-O') + 1]
    if scenario.startswith('wrapper-'):
        exit_code = '23' if scenario == 'wrapper-child-failed' else '0'
        Path(out).write_text(
            '#!/usr/bin/env bash\n'
            f'printf "%s" "$*" > "{root}/child-arg"\n'
            f'exit {exit_code}\n'
        )
    else:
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
    elif scenario == 'wrong-major': cand = f'{other_major}.12'
    elif scenario == 'alpha': cand = f'{major}.0~alpha1'
    elif scenario == 'beta': cand = f'{major}.0-beta2'
    elif scenario == 'rc': cand = f'{major}.0~RC1'
    elif scenario == 'version-mismatch' and pkg == 'mongodb-org-server':
        cand = f'{major}.1'
    print(f'{pkg}:')
    print('  Installed: (none)')
    print(f'  Candidate: {cand}')
    if scenario == 'large':
        for i in range(10000):
            print('  additional repository metadata line')
elif name == 'apt-get':
    isolated = any('sourceparts=-' in a for a in args)
    if 'update' in args:
        if scenario == 'source-failed' and isolated:
            sys.exit(100)
    elif 'download' in args:
        assert isolated
        if scenario == 'download-failed':
            sys.exit(100)
        pkgs = ['mongodb-org', 'mongodb-org-server']
        if scenario == 'missing-archive':
            pkgs = pkgs[:1]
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
elif name == 'mongod':
    ver = f'{other_major}.12' if scenario == 'wrong-runtime' else version
    print(f'db version v{ver}')
    print('Build Info: { "version": "' + ver + '" }')
else:
    raise RuntimeError(name)
'''


def prepare(root, major, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'curl', 'wget', 'gpg',
                 'apt-cache', 'apt-get', 'systemctl', 'mongod'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    distro, ver, codename = 'debian', '13', 'trixie'
    if scenario.startswith('ubuntu') or scenario == 'old-ubuntu':
        distro, ver, codename = 'ubuntu', '24.04', 'noble'
    if scenario == 'old-debian':
        ver = '12'
    if scenario == 'old-ubuntu':
        ver = '22.04'
    if scenario == 'other-os':
        distro = 'fedora'
    if scenario == 'bad-codename':
        codename = ''
    os_release = f'ID={distro}\nVERSION_ID={ver}\nVERSION_CODENAME={codename}\nPRETTY_NAME=Mock\n'
    if scenario == 'ubuntu-codename':
        os_release += 'UBUNTU_CODENAME=noble\n'
        os_release = os_release.replace('VERSION_CODENAME=noble', 'VERSION_CODENAME=derivative')
    (root / 'etc/os-release').write_text(os_release)
    if scenario != 'no-systemd':
        (root / 'run/systemd/system').mkdir(parents=True)
    if scenario == 'custom-source':
        (root / f'etc/apt/sources.list.d/mongodb-org-{major}.list').write_text('custom mongo source\n')
    if scenario == 'duplicate-source':
        other = '8.0' if major == '9.0' else '9.0'
        (root / f'etc/apt/sources.list.d/mongodb-org-{other}.list').write_text(
            f'deb https://repo.mongodb.org/apt/debian trixie/mongodb-org/{other} main\n'
        )
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
               MONGO_TEST_ROOT=str(root), MONGO_TEST_MAJOR=str(major), MONGO_TEST_SCENARIO=scenario)
    env.pop('MONGO_VERSION', None)
    return env


def adapt(text, root, scenario='fresh'):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('/usr/bin/mongod', str(root / 'bin/mongod'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$MONGO_TEST_ROOT/scratch.XXXXXX")')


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


main_source = (ROOT / 'basic/mongo.sh').read_text()
wrapper_source = (ROOT / 'basic/mongoDB.sh').read_text()

scenarios = [
    'fresh', 'ubuntu24', 'ubuntu-codename', 'arm64', 'repeat', 'large',
    'old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux',
    'non-root', 'no-systemd', 'other-major', 'custom-source', 'duplicate-source',
    'key-failed', 'gpg-failed', 'source-failed', 'cache-failed',
    'none', 'empty', 'wrong-major', 'alpha', 'beta', 'rc',
    'version-mismatch', 'downgrade', 'download-failed', 'missing-archive',
    'install-failed', 'wrong-installed', 'service-failed', 'wrong-runtime',
]
successes = set(scenarios[:6])
pre_apt_failures = {
    'old-debian', 'old-ubuntu', 'other-os', 'bad-codename', 'no-linux',
    'non-root', 'no-systemd', 'other-major', 'custom-source', 'duplicate-source',
}
total = 0

for major in ('9.0', '8.0'):
    for scenario in scenarios:
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            root = Path(directory)
            env = prepare(root, major, scenario)
            script = root / 'mongo.sh'
            script.write_text(adapt(main_source, root, scenario))
            result = subprocess.run(
                ['bash', str(script), major],
                env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
            )
            expected_success = scenario in successes
            assert (result.returncode == 0) == expected_success, (major, scenario, result.stdout, result.stderr)
            calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
            assert not any('upgrade' in c for c in calls)
            if scenario in pre_apt_failures:
                assert not any(c[0] == 'apt-get' for c in calls), (major, scenario, calls)
            if expected_success:
                config = (root / f'etc/apt/sources.list.d/mongodb-org-{major}.list').read_text()
                if scenario.startswith('ubuntu'):
                    assert f'https://repo.mongodb.org/apt/ubuntu noble/mongodb-org/{major} multiverse\n' in config, config
                else:
                    assert f'https://repo.mongodb.org/apt/debian trixie/mongodb-org/{major} main\n' in config, config
                if scenario == 'arm64':
                    assert 'arch=arm64' in config, config
                assert ['systemctl', 'daemon-reload'] in calls
                assert ['systemctl', 'enable', '--now', 'mongod'] in calls
                assert ['systemctl', 'is-active', '--quiet', 'mongod'] in calls
                assert ['systemctl', 'is-enabled', '--quiet', 'mongod'] in calls
                assert ['mongod', '--version'] in calls
                if scenario == 'repeat':
                    assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                    assert '跳过下载与安装' in result.stdout
                else:
                    assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                assert '安装完成' in result.stdout
            else:
                assert '安装完成' not in result.stdout
                if scenario not in ('wrong-installed', 'service-failed', 'wrong-runtime'):
                    assert not (root / 'installed').exists(), (major, scenario, calls)
            assert not list(root.glob('scratch.*'))
            total += 1
            print(f'PASS MongoDB {major}: {scenario}')

cli_cases = [
    ('default-non-interactive', [], {}, '9.0', True),
    ('flag-space', ['--version', '8.0'], {}, '8.0', True),
    ('flag-equals', ['--version=9.0'], {}, '9.0', True),
    ('env-only', [], {'MONGO_VERSION': '8.0'}, '8.0', True),
    ('cli-overrides-env', ['9.0'], {'MONGO_VERSION': '8.0'}, '9.0', True),
    ('help', ['--help'], {}, '9.0', True),
    ('invalid-version', ['7.0'], {}, '9.0', False),
    ('invalid-env', [], {'MONGO_VERSION': '7.0'}, '9.0', False),
    ('unknown-flag', ['--foo'], {}, '9.0', False),
    ('extra-arg', ['9.0', '8.0'], {}, '9.0', False),
    ('duplicate-version', ['--version', '9.0', '8.0'], {}, '9.0', False),
]
for name, argv, extra_env, major, expected_success in cli_cases:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, major, 'fresh')
        env.update(extra_env)
        script = root / 'mongo.sh'
        script.write_text(adapt(main_source, root))
        result = subprocess.run(
            ['bash', str(script)] + argv,
            env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
        )
        assert (result.returncode == 0) == expected_success, (name, result.stdout, result.stderr)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if name == 'help':
            assert '用法' in result.stdout and calls == []
        elif expected_success:
            config = (root / f'etc/apt/sources.list.d/mongodb-org-{major}.list').read_text()
            assert f'trixie/mongodb-org/{major} main' in config
            assert '安装完成' in result.stdout
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS cli: {name}')

for name, user_input, major, expected_success in [
    ('tty-default-enter', '\n', '9.0', True),
    ('tty-select-8.0', '8.0\n', '8.0', True),
    ('tty-invalid', '7.0\n', '9.0', False),
]:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, major, 'fresh')
        script = root / 'mongo.sh'
        script.write_text(adapt(main_source, root))
        code, output = run_with_pty(['bash', str(script)], env, user_input)
        assert (code == 0) == expected_success, (name, code, output)
        calls = [json.loads(line) for line in (root / 'calls').read_text().splitlines()] if (root / 'calls').exists() else []
        if expected_success:
            config = (root / f'etc/apt/sources.list.d/mongodb-org-{major}.list').read_text()
            assert f'trixie/mongodb-org/{major} main' in config
        else:
            assert not any(c[0] == 'apt-get' for c in calls)
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS interactive: {name}')

for scenario in ('wrapper-curl', 'wrapper-wget', 'wrapper-download-failed', 'wrapper-child-failed', 'wrapper-extra-arg'):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, '8.0', scenario)
        adapted = adapt(wrapper_source, root)
        if scenario == 'wrapper-wget':
            adapted = adapted.replace('if command -v curl >/dev/null; then', 'if false; then')
        script = root / 'mongoDB.sh'
        script.write_text(adapted)
        argv = ['extra'] if scenario == 'wrapper-extra-arg' else []
        result = subprocess.run(
            ['bash', str(script)] + argv,
            env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
        )
        expected = {
            'wrapper-curl': 0,
            'wrapper-wget': 0,
            'wrapper-download-failed': 22,
            'wrapper-child-failed': 23,
            'wrapper-extra-arg': 1,
        }[scenario]
        assert result.returncode == expected, (scenario, result.stdout, result.stderr)
        if expected == 0:
            assert (root / 'child-arg').read_text() == '8.0'
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS wrapper mongoDB.sh: {scenario}')

print(f'{total} 个隔离模拟场景通过；涵盖 mongo.sh（9.0/8.0、Debian/Ubuntu、参数/环境变量/默认最新/交互选择）与 mongoDB.sh 包装入口。未进行 Linux 实机安装。')
