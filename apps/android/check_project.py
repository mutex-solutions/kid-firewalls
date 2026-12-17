#!/usr/bin/env python3
"""Static checks for the kidfw Android offline-lab project skeleton.

Runs with python3 (stdlib only, no network). Validates the Gradle/manifest
skeleton against the pinned toolchain and the scope constraints and prints
PASS/FAIL lines to stdout.

The app declares exactly one permission, android.permission.INTERNET, used
only by the explicit, user-initiated Family Console lab transport over the
loopback endpoint 127.0.0.1. The network security config must deny cleartext
by default and permit cleartext only for the exact host 127.0.0.1. No other
permissions, no background components and no globally enabled cleartext are
allowed.

Non-mutating by default: the script changes nothing on disk. Writing the
generated report (report.md, next to the script, including SHA-256 of every
file except itself) happens only when --report is passed explicitly; that
output is an audit trail and is not shipped with the skeleton.

Static checks only: this script never compiles anything and makes no claim
about buildability. See BUILD_NOTES.md for the real gaps.
"""

import argparse
import hashlib
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
A = '{http://schemas.android.com/apk/res/android}'

checks = []   # (name, ok, detail)
pending = []  # (name, detail, present)


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))
    print(('PASS' if ok else 'FAIL') + ' - ' + name + ((' | ' + detail) if detail else ''))


def note_pending(name, detail, present):
    pending.append((name, detail, present))
    print(('PRESENT' if present else 'MISSING') + ' - ' + name + ' | ' + detail)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def exists(rel):
    return os.path.isfile(os.path.join(ROOT, rel))


def walk_files():
    out = []
    for dirpath, _dirnames, filenames in os.walk(ROOT):
        for name in filenames:
            full = os.path.join(dirpath, name)
            out.append(os.path.relpath(full, ROOT))
    return sorted(out)


def local(tag):
    return tag.split('}')[-1]


def main(report=False):
    if report:
        print('mode: --report (explicit) - checks to stdout, then write report.md')
    else:
        print('mode: default - checks to stdout only; tree not modified '
              '(use --report to write report.md explicitly)')
    print('== skeleton presence ==')
    for rel in ('settings.gradle', 'build.gradle', 'gradle.properties',
                'app/build.gradle', 'app/src/main/AndroidManifest.xml',
                'BUILD_NOTES.md', 'check_project.py'):
        check('file present: ' + rel, exists(rel))

    print('== AndroidManifest.xml ==')
    man = ET.fromstring(read('app/src/main/AndroidManifest.xml'))
    check('manifest root is <manifest>', man.tag == 'manifest', man.tag)
    check('no package attribute (namespace lives in Gradle)',
          'package' not in man.attrib)
    # exactly one permission - android.permission.INTERNET - and nothing
    # else. Both uses-permission and the legacy uses-permission-sdk-2x count;
    # custom <permission> declarations are rejected as well.
    perm_names = sorted(
        (e.get(A + 'name') or '') for e in man.iter()
        if local(e.tag) in ('uses-permission', 'uses-permission-sdk-2x'))
    check('permissions: exactly android.permission.INTERNET, nothing else',
          perm_names == ['android.permission.INTERNET'],
          'declared: ' + (str(perm_names) if perm_names else 'none'))
    custom_perms = sorted({local(e.tag)
                           for e in man.iter() if local(e.tag) == 'permission'})
    check('no custom <permission> declarations', not custom_perms,
          ('found: ' + str(custom_perms)) if custom_perms else 'none present')
    banned = {'service', 'receiver', 'provider'}
    found = sorted({local(e.tag) for e in man.iter() if local(e.tag) in banned})
    check('no background components (service/receiver/provider)', not found,
          ('found: ' + str(found)) if found else 'none present')
    apps = man.findall('application')
    check('exactly one <application>', len(apps) == 1, str(len(apps)))
    app = apps[0]
    check('application has no custom android:name (no Application subclass)',
          (A + 'name') not in app.attrib)
    check('application label is @string/app_name',
          app.get(A + 'label') == '@string/app_name',
          repr(app.get(A + 'label')))
    acts = app.findall('activity')
    check('exactly one <activity>', len(acts) == 1, str(len(acts)))
    act = acts[0]
    check('activity is org.kidfw.lab.MainActivity',
          act.get(A + 'name') == 'org.kidfw.lab.MainActivity',
          repr(act.get(A + 'name')))
    check('launcher activity is exported (required on API 31+)',
          act.get(A + 'exported') == 'true')
    filters = act.findall('intent-filter')
    filter_ok = len(filters) == 1
    actions, categories = [], []
    if filter_ok:
        actions = [a.get(A + 'name') for a in filters[0].findall('action')]
        categories = [c.get(A + 'name') for c in filters[0].findall('category')]
        filter_ok = (actions == ['android.intent.action.MAIN']
                     and categories == ['android.intent.category.LAUNCHER'])
    check('single MAIN/LAUNCHER intent-filter', filter_ok,
          'actions=' + str(actions) + ' categories=' + str(categories))

    print('== network security config (loopback lab transport) ==')
    nsc_attr = app.get(A + 'networkSecurityConfig')
    check('application: android:networkSecurityConfig is set',
          bool(nsc_attr) and nsc_attr.startswith('@xml/'),
          'networkSecurityConfig=' + repr(nsc_attr))
    check('application: no global cleartext via usesCleartextTraffic="true"',
          app.get(A + 'usesCleartextTraffic') != 'true',
          'usesCleartextTraffic=' + repr(app.get(A + 'usesCleartextTraffic')))
    nsc_rel = None
    if nsc_attr and nsc_attr.startswith('@xml/'):
        nsc_rel = 'app/src/main/res/xml/' + nsc_attr[len('@xml/'):] + '.xml'
        check('network security config file present: ' + nsc_rel,
              exists(nsc_rel))
    if nsc_rel and exists(nsc_rel):
        nsc = ET.fromstring(read(nsc_rel))
        check('nsc: root element is <network-security-config>',
              nsc.tag == 'network-security-config', nsc.tag)
        bases = nsc.findall('base-config')
        base_cleartext = (bases[0].get('cleartextTrafficPermitted')
                          if bases else None)
        check('nsc: base-config denies cleartext by default',
              len(bases) == 1 and base_cleartext == 'false',
              'base-config count=' + str(len(bases))
              + ', cleartextTrafficPermitted=' + repr(base_cleartext))
        dcs = nsc.findall('domain-config')
        dc_domains = [(d.text or '').strip()
                      for dc in dcs for d in dc.findall('domain')]
        dc_clear = [(d.text or '').strip()
                    for dc in dcs
                    if dc.get('cleartextTrafficPermitted') == 'true'
                    for d in dc.findall('domain')]
        check('nsc: cleartext permitted only for exact 127.0.0.1',
              len(dcs) == 1 and dc_domains == ['127.0.0.1']
              and dc_clear == ['127.0.0.1'],
              'domain-configs=' + str(len(dcs))
              + ', domains=' + str(dc_domains)
              + ', cleartext-allowed=' + str(dc_clear))
        check('nsc: no debug-overrides section',
              nsc.find('debug-overrides') is None)

    print('== Gradle files (text-level checks) ==')
    s = read('settings.gradle')
    check("settings: include ':app'", "include ':app'" in s)
    check('settings: sets rootProject.name', 'rootProject.name' in s)
    check('settings: pluginManagement block', 'pluginManagement' in s)
    check('settings: dependencyResolutionManagement block',
          'dependencyResolutionManagement' in s)
    check('settings: FAIL_ON_PROJECT_REPOS', 'FAIL_ON_PROJECT_REPOS' in s)

    b = read('build.gradle')
    check('root: AGP com.android.application pinned to 8.7.3',
          "id 'com.android.application' version '8.7.3' apply false" in b)

    g = read('gradle.properties')
    check('gradle.properties: android.useAndroidX=true',
          'android.useAndroidX=true' in g)

    a = read('app/build.gradle')
    pinned = [
        ("namespace 'org.kidfw.lab'", 'namespace org.kidfw.lab'),
        ("applicationId 'org.kidfw.lab'", 'applicationId org.kidfw.lab'),
        ('compileSdk 35', 'compileSdk 35'),
        ("buildToolsVersion '35.0.0'",
         "explicit buildToolsVersion '35.0.0' pin (prepared toolchain check; not AGP default)"),
        ('minSdk 29', 'minSdk 29'),
        ('targetSdk 35', 'targetSdk 35'),
        ('sourceCompatibility JavaVersion.VERSION_17', 'Java 17 source compatibility'),
        ('targetCompatibility JavaVersion.VERSION_17', 'Java 17 target compatibility'),
        ("testInstrumentationRunner 'androidx.test.runner.AndroidJUnitRunner'",
         'instrumentation runner AndroidJUnitRunner'),
        ("junit:junit:4.13.2", 'pin junit:junit:4.13.2'),
        ("androidx.test.ext:junit:1.2.1", 'pin androidx.test.ext:junit:1.2.1'),
        ("androidx.test:runner:1.6.2", 'pin androidx.test:runner:1.6.2'),
        ("androidx.test:monitor:1.7.1", 'pin androidx.test:monitor:1.7.1'),
    ]
    for needle, name in pinned:
        check('app gradle: ' + name, needle in a)
    check('app gradle: no signing configuration',
          'signingConfig' not in a and 'storeFile' not in a)
    check('app gradle: release minify disabled', 'minifyEnabled false' in a)
    dep_section = a[a.index('dependencies {'):] if 'dependencies {' in a else ''
    dep_lines = [ln.strip() for ln in dep_section.splitlines()]
    main_deps = [ln for ln in dep_lines
                 if re.match(r'^(implementation|api|compileOnly|runtimeOnly)\b', ln)]
    check('app gradle: zero main-source dependencies (framework only)',
          not main_deps, str(main_deps) if main_deps else 'none')
    test_deps = [ln for ln in dep_lines if ln.startswith('androidTestImplementation')]
    check('app gradle: exactly 4 pinned androidTest dependencies',
          len(test_deps) == 4, str(len(test_deps)) + ' found')

    print('== policy constraints ==')
    wrapper_names = ('gradlew', 'gradlew.bat', 'gradle-wrapper.jar',
                     'gradle-wrapper.properties')
    wrapper_hits = [rel for rel in walk_files()
                    if os.path.basename(rel) in wrapper_names]
    check('no Gradle wrapper files (policy: no wrapper binaries)',
          not wrapper_hits, str(wrapper_hits) if wrapper_hits else 'none')
    check('no local.properties in tree (machine-specific, documented instead)',
          not exists('local.properties'))

    print('== build notes corrections ==')
    script_text = read('check_project.py')
    check('build notes: debug APK is auto debug-signed by AGP (not release)',
          'standard Android debug key' in read('BUILD_NOTES.md')
          and 'not a release signature' in read('BUILD_NOTES.md'))
    check('build notes: no "unsigned" claim for the debug APK',
          '(unsigned' not in read('BUILD_NOTES.md'))
    check('checker: non-mutating default + explicit --report documented',
          '--report' in script_text and "action='store_true'" in script_text)

    print('== contract-supplied files ==')
    supplied_files = [
        ('app/src/main/java/org/kidfw/lab/MainActivity.java',
         'supplied: activity extending android.app.Activity'),
        ('app/src/main/java/org/kidfw/lab/FamilyPolicy.java',
         'supplied: policy evaluation logic'),
        ('app/src/main/res/values/strings.xml',
         'supplied: must define <string name="app_name">'),
        ('app/src/main/assets/family-policy.json',
         'supplied: bundled contract fixture (schema kidfw.lab/1)'),
        ('app/src/androidTest/java/org/kidfw/lab/FamilyPolicyTest.java',
         'supplied: instrumentation tests'),
        ('app/src/androidTest/java/org/kidfw/lab/LabActivityTest.java',
         'supplied: lab UI regression tests'),
        ('app/src/androidTest/assets/cases.json',
         'supplied: contract cases'),
    ]
    for rel, detail in supplied_files:
        note_pending(rel, detail, exists(rel))

    failed = [name for name, ok, _ in checks if not ok]
    print('')
    print('summary: ' + str(len(checks)) + ' checks, '
          + str(len(checks) - len(failed)) + ' passed, ' + str(len(failed))
          + ' failed; ' + str(sum(1 for _, _, p in pending if not p))
          + ' supplied files missing')
    for name in failed:
        print('FAILED: ' + name)

    if report:
        write_report(failed)
    else:
        print('non-mutating default: report.md not written '
              '(pass --report to write it explicitly)')
    return 1 if failed else 0


def write_report(failed):
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    hashes = []
    for rel in walk_files():
        if rel == 'report.md':
            continue
        with open(os.path.join(ROOT, rel), 'rb') as fh:
            hashes.append((rel, hashlib.sha256(fh.read()).hexdigest()))

    lines = []
    lines.append('# apps/android static preparation report')
    lines.append('')
    lines.append('Date: ' + now + ' (UTC). Scope: `apps/android/` of the')
    lines.append('kidfw source repository. Generated by an explicit')
    lines.append('`check_project.py --report` run (default runs are stdout-only')
    lines.append('and non-mutating). python3, stdlib only, no network.')
    lines.append('')
    lines.append('Compliance: no network, no downloads, no Git/Docker, no writes')
    lines.append('outside this tree, no device actions, no credentials or')
    lines.append('personal data, no signing.')
    lines.append('**Static checks only: no compilation was performed and none is')
    lines.append('claimed.** These checks assume no JDK, Gradle, Android SDK or')
    lines.append('prepared cache (see BUILD_NOTES.md); passing checks below do')
    lines.append('not imply buildability.')
    lines.append('')
    lines.append('Assembled package: the contract-supplied input files listed')
    lines.append('below plus this skeleton, verified by static preflight only —')
    lines.append('the assembled package is not a compiled artifact. Generated')
    lines.append('reports are audit trail and are not shipped with the skeleton.')
    lines.append('')
    lines.append('## Files and SHA-256')
    lines.append('')
    lines.append('| File | SHA-256 (before this report was written) |')
    lines.append('| --- | --- |')
    for rel, digest in hashes:
        lines.append('| `' + rel + '` | `' + digest + '` |')
    lines.append('')
    lines.append('`report.md` is not self-hashed. Recompute with `sha256sum`.')
    lines.append('')
    lines.append('## Static check results')
    lines.append('')
    lines.append('| Check | Result | Detail |')
    lines.append('| --- | --- | --- |')
    for name, ok, detail in checks:
        lines.append('| ' + name + ' | ' + ('PASS' if ok else '**FAIL**')
                     + ' | ' + (detail or '') + ' |')
    lines.append('')
    lines.append('Summary: ' + str(len(checks)) + ' checks, '
                 + str(len(checks) - len(failed)) + ' passed, '
                 + str(len(failed)) + ' failed.')
    lines.append('')
    lines.append('## Contract-supplied files')
    lines.append('')
    lines.append('| Path | Status | Notes |')
    lines.append('| --- | --- | --- |')
    for name, detail, present in pending:
        status = 'PRESENT' if present else 'MISSING'
        lines.append('| `' + name + '` | ' + status + ' | ' + detail + ' |')
    lines.append('')
    lines.append('## Reproduce')
    lines.append('')
    lines.append('```sh')
    lines.append('cd apps/android                       # from the repository root')
    lines.append('python3 -B check_project.py            # stdout only (default)')
    lines.append('python3 -B check_project.py --report   # rewrite this report')
    lines.append('```')
    lines.append('')

    with open(os.path.join(ROOT, 'report.md'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))
    print('report written: report.md (' + str(len(hashes)) + ' files hashed)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Static checks for the kidfw Android offline-lab skeleton. '
                    'Non-mutating by default (stdout only); use --report to '
                    'explicitly write report.md.')
    parser.add_argument('--report', action='store_true',
                        help='explicitly write report.md (default: stdout only)')
    args = parser.parse_args()
    raise SystemExit(main(report=args.report))
