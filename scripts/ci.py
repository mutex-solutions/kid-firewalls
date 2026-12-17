#!/usr/bin/env python3
"""Run the same checks locally and in GitHub Actions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'qa'))
sys.path.insert(0, str(ROOT / 'backend'))
import release
import settings


def run(*command):
    # Isolate tests and smoke sessions from the operator's own settings.
    env = {k:v for k,v in os.environ.items() if not k.startswith('KIDFW_')}
    env.update(PYTHONPATH=str(ROOT / 'backend'), PYTHONDONTWRITEBYTECODE='1')
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def py(*args):
    run(sys.executable, '-B', *args)


def source_snapshot():
    names = (ROOT / 'config/sources.txt').read_text(encoding='utf-8').splitlines()
    release.require(names == sorted(set(names)) and 'config/sources.txt' in names,
                    'source list must be unique and sorted')
    inputs = {}
    for name in names:
        src = ROOT / name
        release.require(src.is_file() and src.resolve() == src and ROOT in src.parents
                        and '..' not in src.parts, 'invalid source path')
        data = src.read_bytes()
        release.validate(name, data)
        inputs[name] = data
    return inputs


def versions():
    cfg = settings.DEFAULTS
    version, build = settings.VERSION, settings.BUILD
    android = (ROOT / 'apps/android/app/build.gradle').read_text()
    release.require(f"versionName '{version}'" in android and f'versionCode {build}\n' in android,
                    'Android metadata differs from defaults')
    for name in ['apps/ios/KidFirewallLab.xcodeproj/project.pbxproj', 'qa/apple-overlay/project.pbxproj']:
        project = (ROOT / name).read_text()
        for key, expected in [('MARKETING_VERSION', version), ('CURRENT_PROJECT_VERSION', str(build))]:
            release.require(set(re.findall(key + r' = ([^;]+);', project)) == {expected}, 'Apple version drift')
    release.require(f'v{version}' in (ROOT / 'apps/web/index.html').read_text(), 'web version drift')
    policy = json.loads((ROOT / 'shared/contract/family-policy.json').read_text())
    release.require(policy['schema'] == cfg['policy_schema'], 'contract schema drift')
    from calendar_rules import TIMEZONE
    release.require(TIMEZONE == cfg['timezone'], 'timezone drift')
    for name in ['apps/android/app/src/main/java/org/kidfw/lab/FamilyTransport.java',
                 'apps/ios/KidFirewallLabApp.swift']:
        release.require(str(cfg['device_port']) in (ROOT / name).read_text(), 'client port drift')
    print(f'Validated version {version}, build {build}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task', choices=['check', 'test', 'smoke', 'android', 'ios', 'package'])
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.task == 'check':
        versions()
        print('Reviewed source files:', len(source_snapshot()))
        py('scripts/verify_sources.py')
    elif args.task == 'test':
        tests = sorted(str(p.relative_to(ROOT)) for name in ('backend', 'qa')
                       for p in (ROOT / name).glob('test_*.py'))
        release.require(bool(tests), 'no tests discovered')
        py('-m', 'unittest', '-q', *tests)
    elif args.task == 'smoke':
        py('qa/aggregate.py')
        py('qa/reliability.py', '--rounds', '6', '--restart-every', '3', '--interval', '0.1')
    elif args.task in ('android', 'ios'):
        versions()
        run('bash', 'scripts/build-' + args.task + '.sh', '--build')
    else:
        versions()
        if not args.output:
            parser.error('package requires --output')
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        release.require(not subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT),
                        'commit or isolate local changes first')
        blob = release.archive(source_snapshot(), commit)
        report = release.verify(blob, commit)
        args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest = args.output / ('kid-firewalls-' + settings.VERSION + '.zip')
        with dest.open('xb') as fp:
            fp.write(blob)
        with dest.with_suffix('.zip.sha256').open('x') as fp:
            fp.write(hashlib.sha256(blob).hexdigest() + '  ' + dest.name + '\n')
        print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    os.umask(0o077)
    main()
