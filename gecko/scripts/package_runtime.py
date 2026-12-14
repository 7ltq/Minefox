"""Package the complete Minefox runtime, corresponding overlay source and hashes."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import uuid
import zipfile
from patch_frontend import standard_zip

ROOT = Path(__file__).resolve().parents[2]


def digest_file(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def package(directory, output):
    directory = directory.resolve(strict=True)
    manifest = json.loads((directory / 'minefox-package.json').read_text(encoding='utf-8'))
    if manifest.get('application') != 'Minefox' or manifest.get('native_code_modified') is not False:
        raise ValueError('Not a recognized Minefox package')
    if not (directory / 'Minefox.exe').is_file():
        raise ValueError('The launcher is missing')
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / f"Minefox-{manifest['version']}-windows-x64.zip"
    temporary = output / f'.minefox-package-{uuid.uuid4().hex}.zip'
    entries = {}
    for path in sorted(directory.rglob('*')):
        if path.is_file():
            if path.is_symlink() or not path.resolve().is_relative_to(directory):
                raise ValueError(f'Unexpected package link: {path}')
            entries[path.relative_to(directory).as_posix()] = path

    source_roots = ('gecko', 'crates', 'scripts', 'assets', 'docs', 'installer', '.github')
    allowed = {'.py', '.rs', '.toml', '.lock', '.json', '.ini', '.html', '.css', '.js',
               '.cjs', '.mjs', '.png', '.ico', '.svg', '.md', '.txt', '.ps1', '.bat', '.yml', '.yaml', '.iss'}
    for folder in source_roots:
        for path in sorted((ROOT / folder).rglob('*')):
            if (not path.is_file() or path.suffix not in allowed
                    or any(part in ('target', '__pycache__', '.git') for part in path.relative_to(ROOT).parts)):
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError(f'Unexpected source link: {path}')
            entries['source/' + path.relative_to(ROOT).as_posix()] = path
    for name in ('README.md', 'CONTRIBUTING.md', 'LICENSE', 'Cargo.toml', 'Cargo.lock', 'build.bat', 'build-all.bat',
                 'build-shell.bat', 'test.bat', 'rust-toolchain.toml', '.gitignore'):
        path = ROOT / name
        if path.is_file():
            entries['source/' + name] = path

    checksums = {}
    with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in sorted(entries.items()):
            checksums[name] = digest_file(path)
            archive.write(path, 'Minefox/' + name)
        # Include the exact changed upstream source/resources, alongside the
        # reviewable patcher and original Mozilla source URL in the notices.
        frontend = json.loads((directory / 'runtime/minefox/frontend-manifest.json').read_text(encoding='utf-8'))
        for report in frontend['archives']:
            if not report['changed_entries']:
                continue
            with zipfile.ZipFile(io.BytesIO(standard_zip((directory / 'runtime' / report['path']).read_bytes())[0])) as upstream:
                for change in report['changed_entries']:
                    name = 'source/modified-mozilla/' + report['path'] + '/' + change['path']
                    content = upstream.read(change['path'])
                    checksums[name] = hashlib.sha256(content).hexdigest()
                    archive.writestr('Minefox/' + name, content)
        sums = ''.join(f'{value}  {name}\n' for name, value in sorted(checksums.items())).encode('utf-8')
        archive.writestr('Minefox/SHA256SUMS.txt', sums)
    # Read every entry back, checking actual packaged bytes against the manifest.
    with zipfile.ZipFile(temporary) as archive:
        expected_names = {'Minefox/' + name for name in checksums} | {'Minefox/SHA256SUMS.txt'}
        if len(archive.namelist()) != len(expected_names) or set(archive.namelist()) != expected_names:
            raise RuntimeError('ZIP contains missing, duplicate or unexpected entries')
        for name, expected in checksums.items():
            value = hashlib.sha256()
            with archive.open('Minefox/' + name) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    value.update(chunk)
            if value.hexdigest() != expected:
                raise RuntimeError(f'Packaged content verification failed: {name}')
    temporary.replace(destination)
    checksum = digest_file(destination)
    destination.with_suffix('.zip.sha256').write_text(f'{checksum}  {destination.name}\n', encoding='ascii')
    return {'zip': str(destination), 'sha256': checksum, 'verified_files': len(checksums),
            'bytes': destination.stat().st_size}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=ROOT / 'dist/Minefox')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    print(json.dumps(package(args.directory, args.output), indent=2))
