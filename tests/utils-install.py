#!/usr/bin/env python3
"""隔离模拟 basic/utils.sh；不访问网络、不安装软件、不修改系统。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'utils-install-tests'
EXPECTED_PACKAGES = ['unzip', 'rsync', 'sqlite3']

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['UTILS_TEST_ROOT'])
scenario = os.environ['UTILS_TEST_SCENARIO']
with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

if name == 'uname':
    print('Darwin' if scenario == 'no-linux' else 'Linux')
elif name == 'apt-get':
    if 'update' in args:
        if scenario == 'update-failed':
            sys.exit(100)
    elif 'install' in args:
        assert '--no-remove' in args
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'unzip':
    if scenario == 'verify-failed':
        sys.exit(1)
    print('UnZip 6.00 of 20 April 2009, by Debian.')
elif name == 'rsync':
    print('rsync  version 3.3.0  protocol version 31')
elif name == 'sqlite3':
    print('3.46.1 2024-08-13 09:16:08')
else:
    raise RuntimeError((name, args))
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'apt-get', 'unzip', 'rsync', 'sqlite3'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc').mkdir(parents=True)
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
    os_release = f'ID={distro}\nVERSION_ID={version}\nPRETTY_NAME="Mock {distro} {version}"\n'
    (root / 'etc/os-release').write_text(os_release)
    return dict(
        os.environ,
        PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
        UTILS_TEST_ROOT=str(root),
        UTILS_TEST_SCENARIO=scenario,
    )


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    if scenario == 'no-apt':
        text = text.replace('command -v apt-get >/dev/null', 'false')
    return text


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/utils.sh').read_text()
    scenarios = [
        'debian', 'subset', 'ubuntu24', 'ubuntu26', 'help',
        'old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root',
        'argument', 'no-apt', 'update-failed', 'install-failed', 'verify-failed',
    ]
    successes = {'debian', 'subset', 'ubuntu24', 'ubuntu26', 'help'}

    try:
        for scenario in scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                script = root / 'utils.sh'
                script.write_text(adapt(source, root, scenario))
                argv = []
                if scenario == 'help':
                    argv = ['--help']
                elif scenario == 'argument':
                    argv = ['extra']
                elif scenario == 'subset':
                    argv = ['unzip', 'sqlite3', 'unzip']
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
                assert not any('upgrade' in c or c[0] == 'apt-mark' for c in calls), (scenario, calls)

                if scenario == 'help':
                    assert '用法' in result.stdout
                    assert not calls
                elif scenario in successes:
                    install_calls = [c for c in calls if c[0] == 'apt-get' and 'install' in c]
                    assert len(install_calls) == 1, install_calls
                    assert '--no-remove' in install_calls[0]
                    if scenario == 'subset':
                        assert 'unzip' in install_calls[0] and 'sqlite3' in install_calls[0]
                        assert 'rsync' not in install_calls[0]
                    else:
                        for pkg in EXPECTED_PACKAGES:
                            assert pkg in install_calls[0], (pkg, install_calls[0])
                        for cmd in ('unzip', 'rsync', 'sqlite3'):
                            assert any(c[0] == cmd for c in calls), (cmd, calls)
                    assert '安装完成' in result.stdout
                else:
                    assert '安装完成' not in result.stdout
                    if scenario != 'verify-failed':
                        assert not (root / 'installed').exists(), (scenario, calls)
                print(f'PASS utils: {scenario}')

        print(f'{len(scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
