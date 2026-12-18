#!/usr/bin/env python3
"""在隔离目录中替换全部外部安装命令；不连接服务器、不修改系统。"""
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'pg-install-tests'
SCRATCH.mkdir(parents=True, exist_ok=True)
MOCK = r'''#!/usr/bin/env python3
import os, sys
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['PG_TEST_ROOT'])
major = os.environ['PG_TEST_MAJOR']
scenario = os.environ['PG_TEST_SCENARIO']
version = major + '.6-1.pgdg13+1'
with (root / 'calls').open('a') as f:
    f.write(name + ' ' + ' '.join(args) + '\n')
if name == 'uname': print('Linux')
elif name == 'dpkg':
    if '--print-architecture' in args: print('amd64')
    elif '--compare-versions' in args: sys.exit(0 if scenario == 'downgrade' else 1)
elif name == 'dpkg-query':
    has_status = any('db:Status-Status' in a for a in args)
    if 'postgresql*' in args:
        if scenario == 'other-major': print('postgresql-16 installed')
        elif scenario == 'meta': print('postgresql installed')
    elif (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        print(f'installed {version}' if has_status else version)
    else: sys.exit(1)
elif name == 'pg_lsclusters':
    if scenario == 'custom-cluster': print(major + ' custom 5433 online postgres /data /log')
    elif scenario == 'repeat': print(major + ' main 5432 online postgres /data /log')
elif name == 'apt-cache':
    if scenario == 'cache-failed': sys.exit(100)
    wrong_major = str(int(major) + 1) + '.1-1.pgdg13+1'
    candidate = {'none': '(none)', 'wrong-major': wrong_major,
                 'beta': major + 'beta4-1.pgdg13+1', 'distro': major + '.6-1'}.get(scenario, version)
    print('  Candidate: ' + candidate)
    if scenario == 'large':
        for i in range(10000): print('  additional repository metadata')
elif name in ('curl', 'wget'):
    if scenario == 'wrapper-download-failed': sys.exit(22)
    out = args[args.index('-o') + 1] if '-o' in args else args[args.index('-O') + 1]
    if scenario.startswith('wrapper-'):
        exit_code = '23' if scenario == 'wrapper-child-failed' else '0'
        Path(out).write_text(
            '#!/usr/bin/env bash\n'
            f'printf "%s" "$*" > "{root}/child-arg"\n'
            f'exit {exit_code}\n'
        )
    else:
        Path(out).write_text('mock key')
elif name == 'apt-get':
    if scenario == 'source-failed' and any('sourceparts=' in a for a in args): sys.exit(100)
    if 'download' in args:
        assert 'Dir::Etc::sourcelist=/dev/null' in args
        parts = [a.split('=', 1)[1] for a in args if a.startswith('Dir::Etc::sourceparts=')]
        assert len(parts) == 1 and (Path(parts[0]) / 'pgdg.sources').is_file()
        for package in ('postgresql-', 'postgresql-client-'):
            Path(package + major + '_mock.deb').write_text('mock package')
    if 'install' in args and any(a.endswith('.deb') for a in args):
        assert '--no-remove' in args
        if scenario == 'install-failed': sys.exit(100)
        (root / 'installed').touch()
        config = root / 'etc' / 'postgresql' / major / 'main'
        config.mkdir(parents=True, exist_ok=True)
        (config / 'postgresql.conf').touch()
        (config / 'start.conf').write_text('auto\n')
elif name == 'systemctl':
    if scenario == 'service-failed' and 'start' in args: sys.exit(1)
elif name == 'runuser':
    if 'SHOW server_version_num' in args:
        print('160006' if scenario == 'wrong-runtime' else str(int(major)*10000 + 6))
    else: print('PostgreSQL ' + version)
else: raise RuntimeError(name)
'''


def prepare(root, major, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'pg_lsclusters', 'apt-cache',
                 'curl', 'wget', 'apt-get', 'systemctl', 'runuser'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    (root / 'etc/os-release').write_text('ID=debian\nVERSION_ID=13\nVERSION_CODENAME=trixie\n')
    (root / 'run/systemd/system').mkdir(parents=True)
    if scenario == 'repeat':
        config = root / 'etc' / 'postgresql' / str(major) / 'main'
        config.mkdir(parents=True, exist_ok=True)
        (config / 'postgresql.conf').touch()
        (config / 'start.conf').write_text('auto\n')
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
               PG_TEST_ROOT=str(root), PG_TEST_MAJOR=str(major), PG_TEST_SCENARIO=scenario)
    env.pop('PG_VERSION', None)
    return env


def adapt(source, root):
    adapted = source.replace('/etc/', str(root / 'etc') + '/')
    adapted = adapted.replace('/usr/share/postgresql-common/', str(root / 'share') + '/')
    adapted = adapted.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    adapted = adapted.replace('$EUID -eq 0', '0 -eq 0')
    return adapted.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$PG_TEST_ROOT/scratch.XXXXXX")')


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


main_source = (ROOT / 'basic/pg.sh').read_text()
wrappers = {v: (ROOT / f'basic/PG{v}.sh').read_text() for v in (17, 18)}
assert wrappers[17].replace(' 17\n', ' 18\n') == wrappers[18]

scenarios = ['fresh', 'repeat', 'large', 'other-major', 'meta', 'custom-cluster',
             'cache-failed', 'none', 'wrong-major', 'beta', 'distro', 'downgrade',
             'source-failed', 'install-failed', 'service-failed', 'wrong-runtime']
total = 0

for major in (17, 18, 19):
    for scenario in scenarios:
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            root = Path(directory)
            env = prepare(root, major, scenario)
            script = root / 'pg.sh'
            script.write_text(adapt(main_source, root))
            result = subprocess.run(['bash', str(script), str(major)], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            expected_success = scenario in ('fresh', 'repeat', 'large')
            assert (result.returncode == 0) == expected_success, (major, scenario, result.stdout, result.stderr)
            calls = (root / 'calls').read_text() if (root / 'calls').exists() else ''
            if scenario in ('other-major', 'meta', 'custom-cluster'):
                assert 'apt-get' not in calls, calls
            if scenario in ('cache-failed', 'none', 'wrong-major', 'beta', 'distro', 'downgrade', 'source-failed'):
                assert not (root / 'installed').exists(), calls
            if expected_success:
                assert f'postgresql@{major}-main' in calls
                assert 'SHOW server_version_num' in calls
                assert ' upgrade' not in calls
                if scenario == 'repeat':
                    assert ' download ' not in calls, calls
                    assert '跳过下载与安装' in result.stdout
                else:
                    assert ' download ' in calls, calls
            assert not list(root.glob('scratch.*'))
            total += 1
            print(f'PASS PG{major}: {scenario}')

cli_cases = [
    ('flag-space', ['--version', '19'], {}, 19, True),
    ('flag-equals', ['--version=18'], {}, 18, True),
    ('env-only', [], {'PG_VERSION': '17'}, 17, True),
    ('cli-overrides-env', ['19'], {'PG_VERSION': '17'}, 19, True),
    ('help', ['--help'], {}, 17, True),
    ('non-interactive-missing', [], {}, 17, False),
    ('invalid-version', ['16'], {}, 17, False),
    ('invalid-env', [], {'PG_VERSION': '20'}, 17, False),
    ('unknown-flag', ['--foo'], {}, 17, False),
    ('extra-arg', ['17', '18'], {}, 17, False),
]
for name, argv, extra_env, major, expected_success in cli_cases:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, major, 'fresh')
        env.update(extra_env)
        script = root / 'pg.sh'
        script.write_text(adapt(main_source, root))
        result = subprocess.run(['bash', str(script)] + argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == expected_success, (name, result.stdout, result.stderr)
        calls = (root / 'calls').read_text() if (root / 'calls').exists() else ''
        if name == 'help':
            assert '用法' in result.stdout and calls == ''
        elif expected_success:
            assert f'postgresql@{major}-main' in calls
        else:
            assert 'apt-get' not in calls
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS cli: {name}')

for name, user_input, major, expected_success in [
    ('tty-select-19', '19\n', 19, True),
    ('tty-invalid', '16\n', 17, False),
]:
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        env = prepare(root, major, 'fresh')
        script = root / 'pg.sh'
        script.write_text(adapt(main_source, root))
        code, output = run_with_pty(['bash', str(script)], env, user_input)
        assert (code == 0) == expected_success, (name, code, output)
        calls = (root / 'calls').read_text() if (root / 'calls').exists() else ''
        if expected_success:
            assert f'postgresql@{major}-main' in calls
        else:
            assert 'apt-get' not in calls
        assert not list(root.glob('scratch.*'))
        total += 1
        print(f'PASS interactive: {name}')

for major, wrapper_source in wrappers.items():
    for scenario in ('wrapper-curl', 'wrapper-wget', 'wrapper-download-failed', 'wrapper-child-failed', 'wrapper-extra-arg'):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            root = Path(directory)
            env = prepare(root, major, scenario)
            adapted = adapt(wrapper_source, root)
            if scenario == 'wrapper-wget':
                adapted = adapted.replace('if command -v curl >/dev/null; then', 'if false; then')
            script = root / f'PG{major}.sh'
            script.write_text(adapted)
            argv = ['extra'] if scenario == 'wrapper-extra-arg' else []
            result = subprocess.run(['bash', str(script)] + argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            expected = {
                'wrapper-curl': 0,
                'wrapper-wget': 0,
                'wrapper-download-failed': 22,
                'wrapper-child-failed': 23,
                'wrapper-extra-arg': 1,
            }[scenario]
            assert result.returncode == expected, (major, scenario, result.stdout, result.stderr)
            if expected == 0:
                assert (root / 'child-arg').read_text() == str(major)
            assert not list(root.glob('scratch.*'))
            total += 1
            print(f'PASS wrapper PG{major}: {scenario}')

print(f'{total} 个隔离模拟场景通过；涵盖 pg.sh（17/18/19、参数/环境变量/交互选择）与 PG17/PG18 包装入口。未进行 Linux 实机安装。')
