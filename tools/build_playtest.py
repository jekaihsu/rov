"""Bundle tracked game files into player ZIPs without uploading or modifying the checkout."""

import argparse
from hashlib import file_digest
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from playtest_runtime import build_runtime

ROOT = Path(__file__).resolve().parents[1]
FOLDER = 'ROV-Solution'
COMMON = (
    'PLAY.cmd', 'LICENSING.md', 'VERSION', 'simulator/playtest.py',
    'simulator/playtest_setup.py', 'simulator/requirements-server.txt',
    # Preserve the relative links in viewer/models/CREDITS.md without shipping source artwork.
    'cad/assets/crew_head_source.md', 'cad/assets/LICENSE-human-head-CC0.txt', 'docs/store/steam/assets/CREDITS.md',
)
REQUIRED = (
    'simulator/qysim/server.py', 'simulator/qysim/model_o_thrust.csv', 'simulator/campaign/schema.json',
    'simulator/campaign/cold_open.json', 'simulator/viewer/index.html', 'simulator/viewer/boot.js',
    'simulator/viewer/menu/previews/harbor_shallows.jpg',
    'simulator/viewer/mission-editor/index.html', 'simulator/viewer/models/CREDITS.md',
    'simulator/viewer/vendor/three/LICENSE', 'simulator/viewer/legal/THIRD_PARTY_NOTICES.txt',
)


def game_files(root):
    """Never glob the working directory for user data, build outputs or local settings."""
    paths = subprocess.check_output([
        'git', 'ls-files', '-z', '--', 'simulator/qysim', 'simulator/campaign', 'simulator/viewer',
    ], cwd=root)
    for name in sorted(paths.decode().split('\0')):
        if name.startswith('simulator/campaign/'):
            if name.endswith('.json') and name.count('/') == 2:
                yield name
        elif name.startswith('simulator/qysim/'):
            if name.endswith(('.py', '.csv', '.npz', '.json')):
                yield name
        elif name.startswith('simulator/viewer/') and not name.startswith('simulator/viewer/instructor/'):
            yield name


def add(archive, name, data):
    """Use stable metadata, executable launchers and line endings appropriate for each OS."""
    entry = ZipInfo(f'{FOLDER}/{name}')
    entry.create_system = 3
    entry.external_attr = (0o100755 if name == 'PLAY.command' else 0o100644) << 16
    if name.endswith(('.cmd', '.command')):
        data = data.replace(b'\r\n', b'\n')
        if name.endswith('.cmd'):
            data = data.replace(b'\n', b'\r\n')
    archive.writestr(entry, data, compress_type=ZIP_DEFLATED)


def package(root, target, output):
    windows = target == 'windows'
    suffix = 'Windows-x64' if windows else 'Source'
    path = output / f'{FOLDER}-{suffix}.zip'
    names = [*COMMON, *game_files(root)]
    if not windows:
        names.append('PLAY.command')
    missing = set(REQUIRED).difference(names)
    if missing:
        raise ValueError(f'Missing tracked game files: {sorted(missing)}')
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp) / path.name
        with ZipFile(staging, 'w') as archive:
            add(archive, 'START-HERE.txt', (root / 'docs/playtest/START-HERE.txt').read_bytes())
            for name in names:
                add(archive, name, (root / name).read_bytes())
            if windows:
                runtime = Path(temp) / 'runtime'
                build_runtime(runtime)
                for file in sorted(runtime.rglob('*')):
                    if file.is_file():
                        add(archive, file.relative_to(temp).as_posix(), file.read_bytes())
        with ZipFile(staging) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f'Invalid archive entry: {bad}')
        staging.replace(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=('windows', 'source', 'both'), default='both')
    parser.add_argument('--output', type=Path, default=ROOT / 'output' / 'playtest')
    args = parser.parse_args()
    targets = ('source', 'windows') if args.target == 'both' else (args.target,)
    for target in targets:
        path = package(ROOT, target, args.output)
        with path.open('rb') as stream:
            digest = file_digest(stream, 'sha256').hexdigest()
        line = f'{digest}  {path.name}\n'
        path.with_suffix('.zip.sha256').write_text(line, encoding='ascii', newline='\n')
        print(line, end='')


if __name__ == '__main__':
    main()
