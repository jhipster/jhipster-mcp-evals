#!/usr/bin/env python3
"""Check that evals still work with the installed JHipster, without Claude or credentials.

usage: selftest.py [<eval> ...]   (default: every eval)

For each eval, it runs the setup commands in an empty workspace, generates the expected apps from expected.jdl,
and checks that `check.py matches` accepts them. It doesn't build the apps, so it can't catch a check that only
fails at build time.
"""
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import check

ROOT = Path(__file__).resolve().parent


def selftest(ev_dir):
    ev = tomllib.loads((ev_dir / 'eval.toml').read_text())
    for key in ('use_case', 'checks'):
        if key not in ev:
            return f'eval.toml has no {key}'
    if ('request' in ev) == ('prompt' in ev):
        return 'eval.toml needs a request or a prompt, not both'
    workspace = Path(tempfile.mkdtemp(prefix=f'selftest-{ev_dir.name}-'))
    try:
        for command in ev.get('setup', []):
            r = subprocess.run(command.format(workspace=workspace, eval=ev_dir, check=f"python3 {ROOT / 'check.py'}"),
                               shell=True, cwd=workspace, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            if r.returncode != 0:
                return f'setup failed: {command}\n{(r.stdout + r.stderr)[-3000:]}'
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
    if (ev_dir / 'expected.jdl').exists():
        try:
            apps = check.expected_apps(ev_dir)
        except SystemExit as e:  # check.py exits with the generator's output when expected.jdl doesn't generate
            return str(e)[-3000:]
        if not apps:
            return 'expected.jdl generated no apps'
        first = next(iter(apps.values()))
        if not check.matches(ev_dir, first.parent if len(apps) > 1 else first):
            return 'check.py matches rejects the apps generated from expected.jdl'
    return None


def main():
    names = sys.argv[1:] or sorted(p.name for p in (ROOT / 'evals').iterdir() if (p / 'eval.toml').exists())
    failed = []
    for name in names:
        print(f'== {name}', flush=True)
        problem = selftest(ROOT / 'evals' / name)
        print(problem or 'ok', flush=True)
        if problem:
            failed.append(name)
    sys.exit(f"Failed: {', '.join(failed)}" if failed else 0)


if __name__ == '__main__':
    main()
