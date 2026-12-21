#!/usr/bin/env python3
"""隔离模拟 basic/bbr.sh 与 basic/BBRv3.sh；不访问网络、不安装软件、不修改系统。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / '.tmp' / 'bbr-install-tests'

V1_FLAGS = 'fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat pse36 clflush mmx fxsr sse sse2 syscall nx lm'
V2_FLAGS = V1_FLAGS + ' ssse3 cx16 sse4_1 sse4_2 popcnt lahf_lm'
V3_FLAGS = V2_FLAGS + ' xsave avx f16c fma movbe avx2 bmi1 bmi2 abm'
V4_FLAGS = V3_FLAGS + ' avx512f avx512dq avx512cd avx512bw avx512vl'

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
assert not any(a.endswith('parts=-') for a in args), args
root = Path(os.environ['BBR_TEST_ROOT'])
scenario = os.environ['BBR_TEST_SCENARIO']
candidate = '6.12.10-x64v3-xanmod1-0~20250115.g123456'
with (root / 'calls').open('a') as f:
    f.write(json.dumps([name] + args) + '\n')

if name == 'uname':
    if '-r' in args:
        print('6.12.0-debian-amd64')
    else:
        print('Darwin' if scenario in ('no-linux', 'wrapper-no-linux') else 'Linux')
elif name == 'dpkg':
    if '--print-architecture' in args:
        print('arm64' if scenario == 'arm64' else 'amd64')
    elif '--compare-versions' in args:
        sys.exit(0 if scenario == 'downgrade' else 1)
elif name == 'dpkg-query':
    has_status = any('db:Status-Status' in a for a in args)
    if (root / 'installed').exists() or scenario in ('repeat', 'downgrade'):
        ver = '6.1.0-old' if scenario == 'wrong-installed' else candidate
        print(f'installed {ver}' if has_status else ver)
    else:
        sys.exit(1)
elif name == 'curl':
    url = next((a for a in args if a.startswith('https://')), '')
    if scenario == 'wrapper-download-failed':
        sys.exit(22)
    if scenario == 'key-fallback' and 'keyserver.ubuntu.com' in url:
        sys.exit(22)
    if scenario == 'key-both-failed':
        sys.exit(22)
    out = Path(args[args.index('-o') + 1])
    if 'raw.githubusercontent.com' in url:
        if scenario == 'wrapper-child-failed':
            out.write_text('exit 23\n')
        else:
            out.write_text('printf "%s" "$*" > "$BBR_TEST_ROOT/child-args"\n')
    else:
        out.write_text('-----BEGIN PGP PUBLIC KEY BLOCK-----\nmock\n')
elif name == 'wget':
    if scenario == 'wrapper-download-failed':
        sys.exit(22)
    out = Path(args[args.index('-O') + 1])
    out.write_text('printf "%s" "$*" > "$BBR_TEST_ROOT/child-args"\n')
elif name == 'gpg':
    if scenario == 'gpg-failed':
        sys.exit(2)
    out = Path(args[args.index('-o') + 1])
    out.write_bytes(b'mock-xanmod-keyring')
elif name == 'apt-cache':
    assert any(a.startswith('Dir::Etc::sourceparts=') and a.endswith('/empty') for a in args)
    assert 'Dir::State::status=/dev/null' in args
    assert 'Dir::Etc::preferences=/dev/null' in args
    if scenario == 'cache-failed':
        sys.exit(100)
    pkg = args[-1]
    cand = candidate
    if scenario == 'candidate-none':
        cand = '(none)'
    elif scenario == 'candidate-empty':
        cand = ''
    print(f'{pkg}:')
    print('  Installed: (none)')
    print(f'  Candidate: {cand}')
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
        if scenario != 'missing-archive':
            spec = args[args.index('download') + 1]
            pkg, ver = spec.split('=', 1)
            assert ver == candidate
            Path(f'{pkg}_mock.deb').write_text('mock deb')
    elif 'install' in args:
        assert '--no-remove' in args
        if any(a.endswith('.deb') for a in args):
            if scenario == 'install-failed':
                sys.exit(100)
            (root / 'installed').touch()
elif name == 'sysctl':
    assert args == ['--system'], args
    if scenario == 'sysctl-nonzero':
        sys.exit(1)
elif name == 'systemctl':
    if 'reboot' in args:
        (root / 'rebooted').touch()
else:
    raise RuntimeError((name, args))
'''


def cpu_flags_for(scenario):
    if scenario == 'debian-v1':
        return V1_FLAGS
    if scenario == 'debian-v2':
        return V2_FLAGS
    if scenario == 'debian-v4':
        return V4_FLAGS
    if scenario == 'cpu-unsupported':
        return 'fpu vme de pse tsc msr pae'
    return V3_FLAGS


def prepare(root, scenario):
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('uname', 'dpkg', 'dpkg-query', 'curl', 'wget', 'gpg',
                 'apt-cache', 'apt-get', 'sysctl', 'systemctl'):
        command = bin_dir / name
        command.write_text(MOCK)
        command.chmod(0o755)
    (root / 'etc/apt/sources.list.d').mkdir(parents=True)
    (root / 'etc/sysctl.d').mkdir(parents=True)
    (root / 'etc/sysctl.conf').write_text('# original sysctl.conf\n')
    (root / 'proc').mkdir(parents=True)
    (root / 'proc/cpuinfo').write_text(
        f'processor\t: 0\nmodel name\t: Mock CPU\nflags\t\t: {cpu_flags_for(scenario)}\n'
    )

    distro, version, codename = 'debian', '13', 'trixie'
    if scenario.startswith('ubuntu') or scenario == 'old-ubuntu':
        distro, version, codename = 'ubuntu', '24.04', 'noble'
    if scenario == 'ubuntu26':
        version, codename = '26.04', 'resolute'
    if scenario == 'old-debian':
        version, codename = '12', 'bookworm'
    if scenario == 'old-ubuntu':
        version, codename = '22.04', 'jammy'
    if scenario == 'other-os':
        distro, codename = 'fedora', 'rawhide'
    (root / 'etc/os-release').write_text(f'ID={distro}\nVERSION_ID={version}\nVERSION_CODENAME={codename}\nPRETTY_NAME="Mock {distro} {version}"\n')

    if scenario != 'no-systemd':
        (root / 'run/systemd/system').mkdir(parents=True)
    if scenario == 'custom-source':
        (root / 'etc/apt/sources.list.d/xanmod-release.list').write_text('deb http://deb.xanmod.org releases main\n')
    if scenario == 'repeat':
        key_path = root / 'etc/apt/keyrings/xanmod-archive-keyring.gpg'
        (root / 'etc/apt/sources.list.d/xanmod-release.list').write_text(
            f'deb [arch=amd64 signed-by={key_path}] https://deb.xanmod.org {codename} main\n'
        )
    if scenario == 'duplicate-source':
        (root / 'etc/apt/sources.list.d/other.list').write_text('deb https://deb.xanmod.org releases main\n')
    if scenario == 'sysctl-override-warn':
        (root / 'etc/sysctl.d/99-z-override.conf').write_text('net.core.default_qdisc=fq\n')

    return dict(
        os.environ,
        PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
        BBR_TEST_ROOT=str(root),
        BBR_TEST_SCENARIO=scenario,
    )


def adapt(text, root, scenario):
    text = text.replace('-o _apt -g root ', '')
    text = text.replace('/etc/', str(root / 'etc') + '/')
    text = text.replace('/usr/share/keyrings', str(root / 'keyrings'))
    text = text.replace('/run/systemd/system', str(root / 'run/systemd/system'))
    text = text.replace('/proc/cpuinfo', str(root / 'proc/cpuinfo'))
    text = text.replace('$EUID -eq 0', '1 -eq 0' if scenario in ('non-root', 'wrapper-non-root') else '0 -eq 0')
    return text.replace('scratch=$(mktemp -d)', 'scratch=$(mktemp -d "$BBR_TEST_ROOT/scratch.XXXXXX")')


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'basic/bbr.sh').read_text()
    assert 'install -d -m 0755 -o _apt -g root "$scratch/debs"' in source
    wrapper = (ROOT / 'basic/BBRv3.sh').read_text()

    scenarios = [
        'debian-v3', 'debian-v1', 'debian-v2', 'debian-v4', 'lts', 'ubuntu24', 'ubuntu26',
        'key-fallback', 'sysctl-nonzero', 'sysctl-override-warn', 'reboot', 'repeat', 'help',
        'old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root', 'no-systemd',
        'arm64', 'cpu-unsupported', 'argument', 'custom-source', 'duplicate-source',
        'update-failed', 'key-both-failed', 'gpg-failed', 'source-failed',
        'cache-failed', 'candidate-none', 'candidate-empty', 'downgrade', 'download-failed',
        'missing-archive', 'install-failed', 'wrong-installed',
    ]
    successes = set(scenarios[:13])
    gate_failures = {
        'old-debian', 'old-ubuntu', 'other-os', 'no-linux', 'non-root', 'no-systemd',
        'arm64', 'cpu-unsupported', 'argument', 'custom-source', 'duplicate-source',
    }

    try:
        for scenario in scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                script = root / 'bbr.sh'
                script.write_text(adapt(source, root, scenario))
                argv = []
                if scenario == 'help':
                    argv = ['--help']
                elif scenario == 'lts':
                    argv = ['--lts']
                elif scenario == 'reboot':
                    argv = ['--reboot']
                elif scenario == 'argument':
                    argv = ['--unknown']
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
                assert (root / 'etc/sysctl.conf').read_text() == '# original sysctl.conf\n'

                if scenario == 'help':
                    assert '用法' in result.stdout
                    assert not calls
                elif scenario in successes:
                    expected_pkg = {
                        'debian-v1': 'linux-xanmod-lts-x64v1',
                        'debian-v2': 'linux-xanmod-x64v2',
                        'debian-v4': 'linux-xanmod-x64v3',
                        'lts': 'linux-xanmod-lts-x64v3',
                    }.get(scenario, 'linux-xanmod-x64v3')
                    source_cfg = (root / 'etc/apt/sources.list.d/xanmod-release.list').read_text()
                    expected_suite = 'resolute' if scenario == 'ubuntu26' else ('noble' if scenario == 'ubuntu24' else 'trixie')
                    assert 'arch=amd64' in source_cfg and f'https://deb.xanmod.org {expected_suite} main' in source_cfg, source_cfg
                    assert any(c[0] == 'apt-cache' and c[-1] == expected_pkg for c in calls), (expected_pkg, calls)
                    assert (root / 'etc/sysctl.d/99-shtools-bbr.conf').read_text() == (
                        'net.core.default_qdisc=fq_pie\nnet.ipv4.tcp_congestion_control=bbr\n'
                    )
                    assert ['sysctl', '--system'] in calls
                    if scenario == 'repeat':
                        assert not any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                        assert '跳过下载与安装' in result.stdout
                    else:
                        assert any(c[0] == 'apt-get' and 'download' in c for c in calls), calls
                    if scenario == 'sysctl-override-warn':
                        assert '检测到更高优先级的 sysctl 配置' in result.stdout
                    assert '安装完成' in result.stdout
                    if scenario == 'key-fallback':
                        curl_urls = [a for c in calls if c[0] == 'curl' for a in c if a.startswith('https://')]
                        assert any('keyserver.ubuntu.com' in u and 'D38D7D1DA1349567ADED882D86F7D09EE734E623' in u for u in curl_urls)
                        assert 'https://dl.xanmod.org/archive.key' in curl_urls
                    if scenario == 'sysctl-nonzero':
                        assert '重启切换内核后生效' in result.stdout
                    if scenario == 'reboot':
                        assert (root / 'rebooted').exists()
                        assert ['systemctl', 'reboot'] in calls
                    else:
                        assert not (root / 'rebooted').exists()
                        assert ['systemctl', 'reboot'] not in calls
                else:
                    assert '安装完成' not in result.stdout
                    assert not (root / 'rebooted').exists()
                    if scenario != 'wrong-installed':
                        assert not (root / 'installed').exists(), (scenario, calls)

                if scenario in gate_failures:
                    assert not any(c[0] == 'apt-get' for c in calls), (scenario, calls)
                assert not list(root.glob('scratch.*')), scenario
                print(f'PASS bbr: {scenario}')

        wrapper_scenarios = [
            'wrapper-help', 'wrapper-non-root', 'wrapper-no-linux',
            'wrapper-curl', 'wrapper-curl-reboot', 'wrapper-wget',
            'wrapper-download-failed', 'wrapper-child-failed',
        ]
        for scenario in wrapper_scenarios:
            with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                root = Path(directory)
                env = prepare(root, scenario)
                adapted = adapt(wrapper, root, scenario)
                if scenario == 'wrapper-wget':
                    adapted = adapted.replace('if command -v curl >/dev/null; then', 'if false; then')
                script = root / 'BBRv3.sh'
                script.write_text(adapted)
                argv = []
                if scenario == 'wrapper-help':
                    argv = ['--help']
                elif scenario == 'wrapper-curl-reboot':
                    argv = ['--reboot']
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
                    'wrapper-non-root': 1,
                    'wrapper-no-linux': 1,
                    'wrapper-curl': 0,
                    'wrapper-curl-reboot': 0,
                    'wrapper-wget': 0,
                    'wrapper-download-failed': 22,
                    'wrapper-child-failed': 23,
                }[scenario]
                assert result.returncode == expected, (scenario, result.stdout, result.stderr)
                child_args = root / 'child-args'
                if scenario in ('wrapper-curl', 'wrapper-wget'):
                    assert child_args.exists() and child_args.read_text() == ''
                elif scenario == 'wrapper-curl-reboot':
                    assert child_args.exists() and child_args.read_text() == '--reboot'
                else:
                    assert not child_args.exists()
                assert not list(root.glob('scratch.*')), scenario
                print(f'PASS entry: {scenario}')

        print(f'{len(scenarios) + len(wrapper_scenarios)} 个隔离模拟场景通过；未进行 Linux 实机安装。')
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
