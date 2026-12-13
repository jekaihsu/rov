"""Bootstrap the local source playtest without modifying the user's Python installation."""
import os
from pathlib import Path
import subprocess
import sys

SIMULATOR = Path(__file__).resolve().parent
ENV = SIMULATOR.parent / '.runtime' / 'playtest' / sys.implementation.cache_tag
STRINGS = {
    'install': 'Setting up ROV Solution. The first launch needs an internet connection.',
    'failed': 'Check your connection, Python venv support and folder permissions, then launch again.',
}


def prepare(environment, requirements):
    """Only reuse an install completed with this interpreter and dependency list."""
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    marker = environment / '.ready'
    signature = f'{Path(sys.executable).resolve()}\n{sys.version}\n'.encode() + requirements.read_bytes()
    if python.is_file() and marker.is_file() and marker.read_bytes() == signature:
        return python

    print(STRINGS['install'], flush=True)
    marker.unlink(missing_ok=True)
    subprocess.run([sys.executable, '-I', '-m', 'venv', environment], check=True)
    subprocess.run([
        python, '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-input',
        'install', '--only-binary=:all:', '-r', requirements,
    ], check=True)
    marker.write_bytes(signature)
    return python


def main():
    try:
        python = prepare(ENV, SIMULATOR / 'requirements-server.txt')
        return subprocess.call([python, '-E', '-s', '-u', SIMULATOR / 'playtest.py'])
    except (OSError, subprocess.CalledProcessError) as error:
        print(error, STRINGS['failed'], sep='\n', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
