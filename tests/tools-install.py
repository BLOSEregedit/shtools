#!/usr/bin/env python3
"""隔离模拟 basic/tools.sh 与 basic/curl-mtr-dig.sh；不访问网络、不安装软件、不修改系统。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'tools-install-tests'
EXPECTED_PACKAGES = [
    'ca-certificates', 'curl', 'mtr-tiny', 'dnsutils', 'jq', 'rsync',
    'htop', 'nload', 'screen', 'tmux', 'unzip', 'sqlite3', 'aria2',
]

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['TOOLS_TEST_ROOT'])
scenario = os.environ['TOOLS_TEST_SCENARIO']
with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

if name == 'uname':
    print('Darwin' if scenario in ('no-linux', 'wrapper-no-linux') else 'Linux')
elif name == 'apt-get':
    if 'update' in args:
        if scenario == 'update-failed':
            sys.exit(100)
    elif 'install' in args:
        assert '--no-remove' in args
        if scenario == 'install-failed':
            sys.exit(100)
        (root / 'installed').touch()
elif name == 'curl':
    if '-o' in args:
        if scenario == 'wrapper-download-failed':
            sys.exit(22)
        out = Path(args[args.index('-o') + 1])
        if any('raw.githubusercontent.com' in a for a in args):
            out.write_text('exit 23\n' if scenario == 'wrapper-child-failed'
                           else 'printf done > "$TOOLS_TEST_ROOT/child-ran"\n')
        else:
            out.write_text('mock')
    else:
        print('curl 8.11.0 (x86_64-pc-linux-gnu) libcurl/8.11.0')
elif name == 'wget':
    if scenario == 'wrapper-download-failed':
        sys.exit(22)
    out = Path(args[args.index('-O') + 1])
    out.write_text('exit 23\n' if scenario == 'wrapper-child-failed'
                   else 'printf done > "$TOOLS_TEST_ROOT/child-ran"\n')
elif name == 'mtr':
    if scenario == 'verify-failed':
        sys.exit(1)
    print('mtr 0.95')
elif name == 'dig':
    print('DiG 9.20.4-Debian', file=sys.stderr)
elif name == 'jq':
    print('jq-1.7.1')
elif name == 'rsync':
    print('rsync  version 3.3.0  protocol version 31')
elif name == 'tmux':
    print('tmux 3.5a')
elif name == 'sqlite3':
    print('3.46.1 2024-08-13 09:16:08')
else:
    raise RuntimeError((name, args))
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'apt-get', 'curl', 'wget', 'mtr', 'dig', 'jq', 'rsync', 'tmux', 'sqlite3'):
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
        TOOLS_TEST_ROOT=str(root),
        TOOLS_TEST_SCENARIO=scenario,
    )


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario in ('non-root', 'wrapper-non-root') else '0 -eq 0')
    if scenario == 'no-apt':
        text = text.replace('command -v apt-get >/dev/null', 'false')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$TOOLS_TEST_ROOT/scratch.XXXXXX")')


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/tools.sh').read_text()
    wrapper = (ROOT / 'basic/curl-mtr-dig.sh').read_text()

    scenarios = [
        'debian', 'ubuntu24', 'ubuntu26', 'help',
        'old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root',
        'argument', 'no-apt', 'update-failed', 'install-failed', 'verify-failed',
    ]
    successes = {'debian', 'ubuntu24', 'ubuntu26', 'help'}

    try:
        for scenario in scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                script = root / 'tools.sh'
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
                assert not any('upgrade' in c or c[0] == 'apt-mark' for c in calls), (scenario, calls)

                if scenario == 'help':
                    assert '用法' in result.stdout
                    assert not calls
                elif scenario in successes:
                    install_calls = [c for c in calls if c[0] == 'apt-get' and 'install' in c]
                    assert len(install_calls) == 1, install_calls
                    for pkg in EXPECTED_PACKAGES:
                        assert pkg in install_calls[0], (pkg, install_calls[0])
                    assert '--no-remove' in install_calls[0]
                    for cmd in ('curl', 'mtr', 'dig', 'jq', 'rsync', 'tmux', 'sqlite3'):
                        assert any(c[0] == cmd for c in calls), (cmd, calls)
                    assert '安装完成' in result.stdout
                else:
                    assert '安装完成' not in result.stdout
                    if scenario not in ('verify-failed',):
                        assert not (root / 'installed').exists(), (scenario, calls)

                if scenario in ('old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root', 'argument', 'no-apt'):
                    assert not any(c[0] == 'apt-get' for c in calls), (scenario, calls)
                print(f'PASS tools: {scenario}')

        wrapper_scenarios = [
            'wrapper-help', 'wrapper-argument', 'wrapper-non-root', 'wrapper-no-linux',
            'wrapper-curl', 'wrapper-wget', 'wrapper-download-failed', 'wrapper-child-failed',
        ]
        for scenario in wrapper_scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                adapted = adapt(wrapper, root, scenario)
                if scenario == 'wrapper-wget':
                    adapted = adapted.replace('if command -v curl >/dev/null; then', 'if false; then')
                script = root / 'curl-mtr-dig.sh'
                script.write_text(adapted)
                argv = ['--help'] if scenario == 'wrapper-help' else (['extra'] if scenario == 'wrapper-argument' else [])
                result = subprocess.run(
                    ['bash', str(script)] + argv,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                expected = {
                    'wrapper-help': 0,
                    'wrapper-argument': 1,
                    'wrapper-non-root': 1,
                    'wrapper-no-linux': 1,
                    'wrapper-curl': 0,
                    'wrapper-wget': 0,
                    'wrapper-download-failed': 22,
                    'wrapper-child-failed': 23,
                }[scenario]
                assert result.returncode == expected, (scenario, result.stdout, result.stderr)
                assert (root / 'child-ran').exists() == (scenario in ('wrapper-curl', 'wrapper-wget'))
                assert not list(root.glob('scratch.*')), scenario
                print(f'PASS entry: {scenario}')

        print(f'{len(scenarios) + len(wrapper_scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
