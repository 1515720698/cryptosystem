#!/usr/bin/env python3
"""Compile the process demo, check three scenarios, and keep full evidence."""

import argparse
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default=os.environ.get('CC', 'cc'))
    parser.add_argument('--bash', default='bash', help='Bash used to reproduce the shell comparisons')
    args = parser.parse_args()
    code = Path(__file__).resolve().parent
    evidence = code.parent / 'evidence'
    evidence.mkdir(exist_ok=True)
    records = []
    log = [f'Host: {platform.platform()}', f'Python: {platform.python_version()}']

    def run(name, argv, cwd, validates, timeout=30):
        log.append(f'\n[{name}]\n$ {shlex.join(argv)}')
        try:
            proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                                  encoding='utf-8', errors='replace', timeout=timeout,
                                  env={**os.environ, 'LC_ALL': 'C'})
            status, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except (OSError, subprocess.TimeoutExpired) as err:
            status, stdout, stderr = None, '', str(err)
        passed = validates(status, stdout, stderr)
        records.append({'case': name, 'command': argv, 'returncode': status,
                        'stdout': stdout, 'stderr': stderr, 'passed': passed})
        log.append(f'returncode={status}\nstdout:\n{stdout}stderr:\n{stderr}')
        log.append('PASS' if passed else 'FAIL')
        return passed

    shell_ok = run('shell_comparison', [args.bash, 'process-demo.sh'], code,
                   lambda rc, out, err: rc == 0 and out.splitlines()[-8:] == [
                       '[exec]', 'before', 'replacement', 'caller-continues', '',
                       '[wait]', 'last_command=0', 'child_exit=7'])
    with tempfile.TemporaryDirectory(prefix='week9-process-') as tmp:
        work = Path(tmp)
        shutil.copyfile(code / 'process-demo.c', work / 'process-demo.c')
        compiler_ok = run('compiler_version', [args.cc, '--version'], work,
                          lambda rc, out, err: rc == 0 and bool(out.strip()))
        if compiler_ok and run('compile', [args.cc, '-std=c11', '-Wall', '-Wextra',
                                          '-Werror', 'process-demo.c', '-o', 'process-demo'],
                               work, lambda rc, out, err: rc == 0):
            # On Windows, cwd does not tell CreateProcess where to find argv[0].
            exe = str(work / 'process-demo.exe') if os.name == 'nt' else './process-demo'
            missing = './this-program-does-not-exist-week9'
            for name, program, child_code, load_error in (
                ('true', '/bin/true', 0, False),
                ('false', '/bin/false', 1, False),
                ('missing_program', missing, 127, True),
            ):
                run(name, [exe, program], work,
                    lambda rc, out, err: rc == 0 and out.strip() == f'child_exit={child_code}'
                    and (err.startswith('execl:') if load_error else not err))

    summary = '\n'.join(f"{r['case']}: {'PASS' if r['passed'] else 'FAIL'}" for r in records)
    (evidence / 'experiment-log.txt').write_text('\n'.join(log) + '\n', encoding='utf-8')
    (evidence / 'results.json').write_text(json.dumps(records, indent=2, ensure_ascii=False) + '\n',
                                           encoding='utf-8')
    print(summary)
    return 0 if shell_ok and len(records) == 6 and all(r['passed'] for r in records) else 1


if __name__ == '__main__':
    raise SystemExit(main())
