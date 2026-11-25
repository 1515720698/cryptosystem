#!/usr/bin/env python3
"""Compile and run Chapter 10 IPC demos in Linux (openEuler WSL2) and record full evidence."""

import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tempfile


def main():
    code_dir = Path(__file__).resolve().parent
    evidence_dir = code_dir.parent / "evidence"
    evidence_dir.mkdir(exist_ok=True)

    records = []
    log = [
        f"Host: {platform.platform()}",
        f"Python: {platform.python_version()}",
    ]

    def run_case(name, argv, cwd, validator, timeout=15):
        log.append(f"\n[{name}]\n$ {shlex.join(argv)}")
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env={**os.environ, "LC_ALL": "C"},
            )
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except (OSError, subprocess.TimeoutExpired) as exc:
            rc, out, err = None, "", str(exc)

        passed = bool(validator(rc, out, err))
        records.append({
            "case": name,
            "command": argv,
            "returncode": rc,
            "stdout": out,
            "stderr": err,
            "passed": passed,
        })
        log.append(f"returncode={rc}\nstdout:\n{out}stderr:\n{err}")
        log.append("PASS" if passed else "FAIL")
        return passed

    with tempfile.TemporaryDirectory(prefix="week10-ipc-") as tmp:
        work = Path(tmp)
        shutil.copyfile(code_dir / "ipc_demo.c", work / "ipc_demo.c")

        cc_ok = run_case(
            "gcc_version",
            ["gcc", "--version"],
            work,
            lambda rc, out, err: rc == 0 and "gcc" in out.lower(),
        )
        compile_ok = False
        if cc_ok:
            compile_ok = run_case(
                "compile_ipc_demo",
                ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "ipc_demo.c", "-o", "ipc_demo"],
                work,
                lambda rc, out, err: rc == 0,
            )

        if compile_ok:
            exe = str(work / "ipc_demo")
            redir_file = str(work / "redirect_out.txt")

            ok1 = run_case(
                "redirect_dup2",
                [exe, "redirect", redir_file, "week10-dup2-ok"],
                work,
                lambda rc, out, err: (
                    rc == 0
                    and "parent_stdout_before_fork=console" in out
                    and "parent_stdout_after_wait=console child_exit=0" in out
                    and (work / "redirect_out.txt").read_text(encoding="utf-8").strip() == "week10-dup2-ok"
                ),
            )
            if ok1:
                redir_content = (work / "redirect_out.txt").read_text(encoding="utf-8").strip()
                log.append(f"[redirect_out.txt content]\n{redir_content}")

            run_case(
                "pipe_normal_eof",
                [exe, "pipe-ok"],
                work,
                lambda rc, out, err: (
                    rc == 0
                    and "keep_write_open=0 bytes=18 eof_seen=1 alarm_interrupted=0 child_exit=0" in out
                    and "msg1:SM3" in out
                    and "msg2:SM4" in out
                ),
            )

            run_case(
                "pipe_missing_close_hang_detected",
                [exe, "pipe-leak"],
                work,
                lambda rc, out, err: (
                    rc == 0
                    and "keep_write_open=1 bytes=18 eof_seen=0 alarm_interrupted=1 child_exit=0" in out
                ),
            )

            run_case(
                "signal_sigaction_alarm",
                [exe, "signal"],
                work,
                lambda rc, out, err: (
                    rc == 0
                    and "after_raise got_usr1=1" in out
                    and "after_alarm got_alarm=1" in out
                ),
            )

    (evidence_dir / "experiment-log.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    (evidence_dir / "results.json").write_text(
        json.dumps(records, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    for rec in records:
        print(f"{rec['case']}: {'PASS' if rec['passed'] else 'FAIL'}")
    return 0 if len(records) == 6 and all(r["passed"] for r in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
