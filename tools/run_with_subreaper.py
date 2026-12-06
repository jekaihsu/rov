"""Run a local command with orphan reaping when a Linux container's PID 1 is not an init.

    (cd simulator && python ../tools/run_with_subreaper.py -- python -m unittest discover -s tests)

This only changes process supervision. It does not modify tests, their timeouts,
or the invoked program's environment. Non-Linux hosts run the command directly.
"""
import ctypes
import os
import signal
import subprocess
import sys


def main():
    command = sys.argv[1:]
    if command and command[0] == '--':
        command = command[1:]
    if not command:
        raise SystemExit('usage: run_with_subreaper.py -- command [args...]')
    if sys.platform != 'linux':
        return subprocess.call(command)
    libc = ctypes.CDLL(None, use_errno=True)
    # PR_SET_CHILD_SUBREAPER: orphaned descendants are adopted here, rather than
    # by a container PID 1 that may never call waitpid.
    if libc.prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'PR_SET_CHILD_SUBREAPER failed')
    child = subprocess.Popen(command)

    def forward(signum, _frame):
        try:
            os.kill(child.pid, signum)
        except ProcessLookupError:
            pass

    signal.signal(signal.SIGINT, forward)
    signal.signal(signal.SIGTERM, forward)
    code = None
    while True:
        try:
            pid, status = os.waitpid(-1, 0)
        except InterruptedError:
            continue
        except ChildProcessError:
            break
        if pid == child.pid:
            code = os.waitstatus_to_exitcode(status)
            child.returncode = code
    if code is None:
        return 1
    return code if code >= 0 else 128 - code


if __name__ == '__main__':
    raise SystemExit(main())
