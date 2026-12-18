"""Build or verify a deterministic source-only archive. No build outputs or state."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import zipfile

ROOT = 'kid-firewalls/'
SOURCE = {'.backend', '.conf', '.css', '.gitignore', '.gradle', '.html', '.java', '.js',
          '.json', '.md', '.pbxproj', '.png', '.properties', '.py', '.sh', '.sha256',
          '.strings', '.swift', '.web', '.xcscheme', '.xml'}
LIMIT = 96 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate(name, raw):
    p = PurePosixPath(name)
    require(name and str(p) == name and not p.is_absolute() and '..' not in p.parts
            and not any(k in p.parts for k in ('.git', '__pycache__', 'private-state'))
            and not re.search(r'[\\:\x00-\x1f]', name), 'invalid archive name')
    require(name in {'config/sources.txt', '.dockerignore', '.gitignore', 'CONTRIBUTING.md',
                       'LICENSE', 'README.md', 'TESTING.md', 'docker-compose.yml', 'preview.py'}
            or name in {'.github/dependabot.yml', '.github/pull_request_template.md'}
            or (len(p.parts) == 3 and p.parts[:2] == ('.github', 'workflows') and p.suffix in ('.yml', '.yaml'))
            or (p.parts[0] in {'apps', 'backend', 'qa', 'shared', 'config', 'scripts', 'docs', 'deploy'}
                and p.suffix in SOURCE and not any(x.startswith('.') for x in p.parts)),
            'unexpected source type')
    if p.suffix == '.png':
        require((name.startswith('apps/ios/Assets.xcassets/AppIcon.appiconset/')
                 or name.startswith('docs/images/'))
                and raw.startswith(b'\x89PNG\r\n\x1a\n') and len(raw) <= 2 * 1024 * 1024,
                'unexpected binary source type')
        return
    text = raw.decode('utf-8')
    require(not re.search(r'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|'
                          r'\b(?:gh[pousr]_|glpat-|github_pat_|ops_)[a-zA-Z0-9_-]{16,}|'
                          r'\bAKIA[A-Z0-9]{16}\b|https?://[^/\s@]+:[^/\s@]+@|'
                          r'\b(?:10|192\.168)\.\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\b|'
                          r'/(?:Users|home|root)/[a-zA-Z0-9_-]+/|op[:][/][/]', text),
            'private data pattern in ' + name)
    if p.suffix == '.json':
        json.loads(text)


def manifest(files):
    return ''.join(f'{digest(data)}  {name}\n' for name, data in sorted(files.items())).encode()


def source_files(repo, commit):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), '-c', 'core.hooksPath=/dev/null', *args])
    require(Path(git('rev-parse', '--show-toplevel').decode().strip()).resolve() == repo.resolve(),
            'use the root of the dedicated source repository')
    require(not git('status', '--porcelain'), 'commit changes before packing')
    head = git('rev-parse', 'HEAD').decode().strip()
    require(commit == head, 'expected commit is not HEAD')
    files = {}
    for record in git('ls-tree', '-rz', head).split(b'\0'):
        if not record:
            continue
        desc, path = record.split(b'\t', 1)
        mode, kind, oid = desc.decode().split()
        name = path.decode()
        require(kind == 'blob' and mode in ('100644', '100755'), 'unsupported tree entry')
        require(not name.startswith(('artifacts/', 'evidence/')), 'extras must be outside Git')
        files[name] = git('cat-file', 'blob', oid)
    return files


def pack(repo, commit):
    return archive(source_files(repo, commit), commit)


def archive(inputs, commit):
    require(re.fullmatch('[0-9a-f]{40}', commit), 'expected a commit ID')
    files = dict(inputs)
    for name, raw in files.items():
        validate(name, raw)
    files['COMMIT'] = (commit + '\n').encode()
    files['SHA256SUMS'] = manifest(files)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(ROOT + name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            z.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return buf.getvalue()


def verify(data, commit, repo=None):
    require(len(data) <= LIMIT, 'package too large')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        require(0 < len(entries) <= 512 and sum(i.file_size for i in entries) <= LIMIT,
                'unexpected archive size')
        files = {}
        for info in entries:
            require(info.filename.startswith(ROOT) and stat.S_ISREG(info.external_attr >> 16),
                    'invalid release member')
            name = info.filename[len(ROOT):]
            require(name not in files, 'duplicate release member')
            raw = z.read(info)
            if name not in ('SHA256SUMS', 'COMMIT'):
                validate(name, raw)
            files[name] = raw
    checks = files.pop('SHA256SUMS', None)
    require(checks == manifest(files), 'manifest mismatch')
    require(files.pop('COMMIT', None) == (commit + '\n').encode(), 'commit mismatch')
    require(all(p in files for p in ['README.md', 'preview.py', 'apps/web/index.html', 'apps/web/hub.js',
                                      'apps/web/compare.js', 'backend/console.py', 'qa/release.py']), 'missing project files')
    if repo:
        require(files == source_files(repo, commit), 'source differs from Git')
    return {'commit':commit, 'files':len(files) + 2, 'bytes':len(data), 'sha256':digest(data)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['pack', 'verify'])
    parser.add_argument('archive', type=Path)
    parser.add_argument('--repo', type=Path)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args()
    require(re.fullmatch('[0-9a-f]{40}', args.commit), 'use a full Git commit hash')
    if args.action == 'pack':
        require(args.repo and not args.archive.exists(), 'need a repo and unused output path')
        data = pack(args.repo, args.commit)
        report = verify(data, args.commit, args.repo)
        with args.archive.open('xb') as fp:
            fp.write(data)
    else:
        require(args.archive.stat().st_size <= LIMIT, 'unexpected verify arguments or size')
        report = verify(args.archive.read_bytes(), args.commit, args.repo)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
