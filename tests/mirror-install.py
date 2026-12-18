#!/usr/bin/env python3
"""隔离模拟 basic/mirror.sh；不访问网络、不修改系统源。"""
import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'mirror-install-tests'

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ['MIRROR_TEST_ROOT'])
scenario = os.environ['MIRROR_TEST_SCENARIO']
with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

if name == 'uname':
    print('Darwin' if scenario == 'no-linux' else 'Linux')
elif name == 'dpkg':
    if '--print-architecture' in args:
        print('arm64' if 'arm64' in scenario else 'amd64')
elif name == 'apt-get':
    if 'update' in args and scenario == 'update-failed':
        sys.exit(100)
else:
    raise RuntimeError((name, args))
'''


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'apt-get'):
        cmd = bin_dir / name
        cmd.write_text(MOCK)
        cmd.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    (root / 'var/backups/shtools-apt-sources').mkdir(parents=True)
    (root / 'etc/apt/sources.list').write_text('deb http://vendor.invalid/debian trixie main\n')
    (root / 'etc/apt/sources.list.d/docker.list').write_text('deb https://download.docker.com/linux/debian trixie stable\n')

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
    (root / 'etc/os-release').write_text(
        f'ID={distro}\nVERSION_ID={version}\nVERSION_CODENAME={codename}\nPRETTY_NAME="Mock {distro} {version}"\n'
    )
    if distro == 'debian':
        (root / 'etc/apt/sources.list.d/debian.sources').write_text('# original debian.sources\n')
    env = dict(
        os.environ,
        PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
        MIRROR_TEST_ROOT=str(root),
        MIRROR_TEST_SCENARIO=scenario,
    )
    env.pop('APT_MIRROR', None)
    return env


def adapt(text, root, scenario):
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/var/backups/', str(root / 'var/backups') + '/')
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario == 'non-root' else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$MIRROR_TEST_ROOT/scratch.XXXXXX")')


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


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/mirror.sh').read_text()
    total = 0

    try:
        cases = [
            ('debian-official', 'debian', [], {}, True, 'https://deb.debian.org/debian'),
            ('debian-tuna', 'debian', ['tuna'], {}, True, 'https://mirrors.tuna.tsinghua.edu.cn/debian'),
            ('debian-ustc', 'debian', ['--mirror', 'ustc'], {}, True, 'https://mirrors.ustc.edu.cn/debian'),
            ('debian-aliyun', 'debian', ['--mirror=aliyun'], {}, True, 'https://mirrors.aliyun.com/debian'),
            ('debian-tencent', 'debian', [], {'APT_MIRROR': 'tencent'}, True, 'https://mirrors.cloud.tencent.com/debian'),
            ('cli-overrides-env', 'debian', ['tuna'], {'APT_MIRROR': 'aliyun'}, True, 'https://mirrors.tuna.tsinghua.edu.cn/debian'),
            ('ubuntu24-official', 'ubuntu24', ['official'], {}, True, 'http://archive.ubuntu.com/ubuntu'),
            ('ubuntu26-official', 'ubuntu26', ['official'], {}, True, 'http://archive.ubuntu.com/ubuntu'),
            ('ubuntu-arm64-official', 'ubuntu-arm64', ['official'], {}, True, 'http://ports.ubuntu.com/ubuntu-ports'),
            ('ubuntu-arm64-tuna', 'ubuntu-arm64', ['tuna'], {}, True, 'https://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports'),
            ('ubuntu-aliyun', 'ubuntu24', ['aliyun'], {}, True, 'https://mirrors.aliyun.com/ubuntu'),
            ('help', 'debian', ['--help'], {}, True, None),
            ('old-debian', 'old-debian', [], {}, False, None),
            ('old-ubuntu', 'old-ubuntu', [], {}, False, None),
            ('other-os', 'other-os', [], {}, False, None),
            ('bad-codename', 'bad-codename', [], {}, False, None),
            ('no-linux', 'no-linux', [], {}, False, None),
            ('non-root', 'non-root', [], {}, False, None),
            ('invalid-mirror', 'debian', ['badmirror'], {}, False, None),
            ('invalid-env', 'debian', [], {'APT_MIRROR': 'badmirror'}, False, None),
            ('unknown-flag', 'debian', ['--foo'], {}, False, None),
            ('extra-arg', 'debian', ['tuna', 'ustc'], {}, False, None),
            ('update-failed', 'update-failed', ['tuna'], {}, False, None),
        ]

        for name, scenario, argv, extra_env, expected_ok, expected_uri in cases:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                env.update(extra_env)
                script = root / 'mirror.sh'
                script.write_text(adapt(source, root, scenario))
                result = subprocess.run(
                    ['bash', str(script)] + argv,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert (result.returncode == 0) == expected_ok, (name, result.stdout, result.stderr)
                # 第三方源必须永远保持原样
                assert (root / 'etc/apt/sources.list.d/docker.list').read_text() == (
                    'deb https://download.docker.com/linux/debian trixie stable\n'
                )
                if name == 'help':
                    assert '用法' in result.stdout
                elif expected_ok:
                    target_name = 'ubuntu.sources' if scenario.startswith('ubuntu') else 'debian.sources'
                    content = (root / 'etc/apt/sources.list.d' / target_name).read_text()
                    assert f'URIs: {expected_uri}\n' in content, content
                    assert 'Managed by shtools/basic/mirror.sh' in (root / 'etc/apt/sources.list').read_text()
                    assert '换源完成' in result.stdout
                elif name == 'update-failed':
                    # 验证失败时自动回滚原有 sources.list 与 debian.sources
                    assert (root / 'etc/apt/sources.list').read_text() == 'deb http://vendor.invalid/debian trixie main\n'
                    assert (root / 'etc/apt/sources.list.d/debian.sources').read_text() == '# original debian.sources\n'
                assert not list(root.glob('scratch.*'))
                total += 1
                print(f'PASS mirror: {name}')

        for name, user_input, expected_ok, expected_uri in [
            ('tty-default-enter', '\n', True, 'https://deb.debian.org/debian'),
            ('tty-select-ustc', 'ustc\n', True, 'https://mirrors.ustc.edu.cn/debian'),
            ('tty-invalid', 'nope\n', False, None),
        ]:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, 'debian')
                script = root / 'mirror.sh'
                script.write_text(adapt(source, root, 'debian'))
                code, output = run_with_pty(['bash', str(script)], env, user_input)
                assert (code == 0) == expected_ok, (name, code, output)
                if expected_ok:
                    content = (root / 'etc/apt/sources.list.d/debian.sources').read_text()
                    assert f'URIs: {expected_uri}\n' in content, content
                total += 1
                print(f'PASS mirror interactive: {name}')

        print(f'{total} 个隔离模拟场景通过；未进行 Linux 实机换源。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
