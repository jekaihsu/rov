"""Stage the self-contained x64 interpreter for the offline Windows playtest."""

import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile


# https://www.python.org/downloads/release/python-31317/
VERSION = '3.13.17'
CPYTHON = f'https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip'
SHA256 = '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'
WHEEL_LOCK = Path(__file__).with_name('playtest') / 'requirements-win.txt'
NOTICE = f"""The bundled CPython {VERSION} distribution is covered by LICENSE.txt.
Its only configuration change is python313._pth, which adds the local simulator
and bundled dependencies to the isolated search path. The interpreter binaries
are unmodified. The dependency licenses are in Lib/site-packages/*.dist-info/.
"""


def _interpreter(destination: Path) -> None:
    with urlopen(CPYTHON, timeout=60) as response:
        archive = response.read()
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise ValueError('Embedded interpreter SHA-256 mismatch')
    with ZipFile(io.BytesIO(archive)) as package:
        package.extractall(destination)
    # Keep isolated mode. No user site, PYTHONPATH, working directory or .pth hooks.
    paths = ['python313.zip', '.', r'Lib\site-packages', r'..\simulator']
    (destination / 'python313._pth').write_bytes(('\r\n'.join(paths) + '\r\n').encode('ascii'))
    (destination / 'NOTICE.txt').write_text(NOTICE, encoding='utf-8', newline='\r\n')


def _dependencies(destination: Path) -> None:
    with tempfile.TemporaryDirectory() as wheelhouse:
        # Do not resolve environment markers against the build host's Python.
        subprocess.run([
            sys.executable, '-m', 'pip', '--isolated', '--disable-pip-version-check', 'download',
            '--platform', 'win_amd64', '--implementation', 'cp', '--python-version', '3.13', '--abi', 'cp313',
            '--only-binary=:all:', '--no-deps', '--require-hashes', '-r', str(WHEEL_LOCK), '-d', wheelhouse,
        ], check=True)
        # These pinned wheels only need site-packages. Keep DLLs, metadata and all license files,
        # without generating console scripts pointing at the builder's absolute Python path.
        for wheel in sorted(Path(wheelhouse).glob('*.whl')):
            with ZipFile(wheel) as package:
                if any(name.partition('/')[0].endswith('.data') for name in package.namelist()):
                    raise ValueError(f'{wheel.name} requires an installation layout change')
                package.extractall(destination / 'Lib' / 'site-packages')


def build_runtime(destination: Path) -> None:
    """Download verified artifacts at build time. The game needs no installer or network access."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise FileExistsError(f'Runtime directory must be empty: {destination}')
    _interpreter(destination)
    _dependencies(destination)
