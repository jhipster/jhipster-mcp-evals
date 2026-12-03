#!/usr/bin/env python3
"""Checks for jhipster-mcp evals.

  check.py matches <eval dir> <workspace>    the apps in <workspace> have the config and entities of the eval's
                                             expected.jdl (generated once with your jhipster, then cached)
      --config KEY,KEY                       compare only these config keys
      --app NAME=KEY,KEY                     for app NAME, compare only these config keys and not its entities
  check.py expected <eval dir>               generate and cache the expected apps (the runner does this first)
  check.py snapshot <dir> <file>             record a hash of every file in <dir>
  check.py unchanged <dir> <file>            fail if any file changed since the snapshot
      --only GLOB                            check only paths that match (repeatable)
      --except GLOB                          ignore paths that match (repeatable)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

CONFIG_KEYS = ['applicationType', 'baseName', 'packageName', 'authenticationType', 'databaseType', 'prodDatabaseType',
               'clientFramework', 'buildTool', 'reactive', 'serviceDiscoveryType', 'serverPort', 'enableTranslation',
               'nativeLanguage', 'languages', 'microfrontends', 'entities']
SKIP_DIRS = {'node_modules', 'target', 'build', '.git', '.gradle', '.angular'}
CACHE = Path(os.environ.get('TMPDIR', '/tmp')) / 'jhipster-mcp-evals' / 'expected'


def apps(root):
    """App directories under root, keyed by baseName."""
    found = {}
    for yo in [root / '.yo-rc.json', *root.glob('*/.yo-rc.json')]:
        if yo.exists():
            config = json.loads(yo.read_text()).get('generator-jhipster', {})
            if config.get('baseName') and config.get('applicationType'):
                found[config['baseName']] = yo.parent
    return found


def norm(value):
    if isinstance(value, list):
        return sorted(str(v) for v in value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


def effective(config):
    """A NoSQL databaseType implies the same dev and prod database, so `databaseType neo4j` alone equals the full form.
    A SQL prodDatabaseType implies `databaseType sql`, JHipster's default, which it doesn't write to .yo-rc.json."""
    config = dict(config)
    db = config.get('databaseType')
    if db and db not in ('sql', 'no'):
        config.setdefault('prodDatabaseType', db)
        config.setdefault('devDatabaseType', db)
    if not db and config.get('prodDatabaseType') in ('postgresql', 'mysql', 'mariadb', 'mssql', 'oracle'):
        config['databaseType'] = 'sql'
    return config


def entity_summary(path):
    e = json.loads(path.read_text())
    fields = {f['fieldName']: {k: norm(f.get(k)) for k in ('fieldType', 'fieldValidateRules', 'fieldValues',
                                                           'fieldValidateRulesMinlength', 'fieldValidateRulesMin')
                               if f.get(k) is not None} for f in e.get('fields', [])}
    rels = {r['relationshipName']: {'type': r.get('relationshipType'), 'to': (r.get('otherEntityName') or '').lower(),
                                    'display': r.get('otherEntityField', 'id')} for r in e.get('relationships', [])}
    for r in e.get('relationships', []):
        # Only User and Authority are built in. JHipster's "X is not declared" hint can lead an agent to mark any entity so.
        if r.get('relationshipWithBuiltInEntity') and (r.get('otherEntityName') or '').lower() not in ('user', 'authority'):
            rels[r['relationshipName']]['builtIn'] = True
    options = {k: e.get(k, 'no') for k in ('pagination', 'dto', 'service', 'microserviceName')}
    return {'fields': fields, 'relationships': rels, 'options': options}


def diff(label, want, have, problems):
    if isinstance(want, dict):
        for k in sorted(set(want) | set(have or {})):
            if k not in (have or {}):
                problems.append(f'{label}.{k}: missing')
            elif k not in want:
                problems.append(f'{label}.{k}: not expected')
            else:
                diff(f'{label}.{k}', want[k], have[k], problems)
    elif want != have:
        problems.append(f'{label}: expected {want!r}, got {have!r}')


def expected_apps(eval_dir):
    jdl = eval_dir / 'expected.jdl'
    version = subprocess.run(['jhipster', '--version'], capture_output=True, text=True).stdout.strip().splitlines()[-1]
    key = hashlib.sha256((jdl.read_text() + version).encode()).hexdigest()[:12]
    out = CACHE / f'{eval_dir.name}-{key}'
    if not (out / 'done').exists():
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        shutil.copy(jdl, out)
        r = subprocess.run(['jhipster', 'jdl', 'expected.jdl', '--skip-install', '--skip-git', '--force', '--no-insight'],
                           cwd=out, capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f'Generating the expected apps from {jdl} failed:\n{r.stdout[-3000:]}{r.stderr[-3000:]}')
        (out / 'done').touch()
    return apps(out)


def matches(eval_dir, workspace, keys=CONFIG_KEYS, app_keys=None):
    """app_keys maps an app to the only config keys to compare for it; its entities aren't compared."""
    want_apps, have_apps = expected_apps(Path(eval_dir)), apps(Path(workspace))
    app_keys = app_keys or {}
    problems = []
    for name, want_dir in sorted(want_apps.items()):
        have_dir = have_apps.get(name)
        if not have_dir:
            problems.append(f"app {name}: not found (found: {', '.join(sorted(have_apps)) or 'none'})")
            continue
        want = json.loads((want_dir / '.yo-rc.json').read_text())['generator-jhipster']
        have = json.loads((have_dir / '.yo-rc.json').read_text())['generator-jhipster']
        want, have = effective(want), effective(have)
        for k in app_keys.get(name, keys):
            if k in want:
                diff(f'{name} config {k}', norm(want[k]), norm(have.get(k)), problems)
        if name in app_keys:
            continue
        want_entities = {p.stem: entity_summary(p) for p in (want_dir / '.jhipster').glob('*.json')}
        have_entities = {p.stem: entity_summary(p) for p in (have_dir / '.jhipster').glob('*.json')}
        diff(f'{name} entity', want_entities, have_entities, problems)
    for name in sorted(set(have_apps) - set(want_apps)):
        problems.append(f'app {name}: not expected')
    print('\n'.join(problems) if problems else f"Matches expected.jdl: {', '.join(sorted(want_apps))}")
    return not problems


def snapshot(root):
    hashes = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            p = Path(dirpath) / f
            hashes[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def options(args, *names):
    """Split repeatable `--name value` options out of args."""
    rest, found, it = [], {n: [] for n in names}, iter(args)
    for a in it:
        if a in found:
            found[a].append(next(it, ''))
        else:
            rest.append(a)
    return rest, found


def unchanged(root, file, only=(), exclude=()):
    if not Path(file).exists():
        print(f'No snapshot at {file}. The runner takes one after setup. With --reference, pass --before <dir>, '
              'the workspace as it was before the change.')
        return False
    before, after = json.loads(Path(file).read_text()), snapshot(Path(root))
    paths = {f for f in set(before) | set(after) if (not only or any(fnmatchcase(f, g) for g in only))
             and not any(fnmatchcase(f, g) for g in exclude)}
    if only and not paths:
        print(f"No files match {' '.join(only)}, so there's nothing to compare. Check the patterns.")
        return False
    changed = sorted(f for f in paths if before.get(f) != after.get(f))
    print('\n'.join(f'changed: {f}' for f in changed) or f'No files changed ({len(paths)} checked)')
    return not changed


def main():
    cmd, *args = sys.argv[1:] or ['help']
    if cmd == 'matches':
        args, opts = options(args, '--config', '--app')
        keys = opts['--config'][-1].split(',') if opts['--config'] else CONFIG_KEYS
        app_keys = dict((a.split('=', 1)[0], a.split('=', 1)[1].split(',')) for a in opts['--app'])
        sys.exit(0 if matches(*args, keys=keys, app_keys=app_keys) else 1)
    if cmd == 'expected':
        print(', '.join(sorted(expected_apps(Path(args[0])))))
        return
    if cmd == 'snapshot':
        Path(args[1]).write_text(json.dumps(snapshot(Path(args[0]))))
        return
    if cmd == 'unchanged':
        args, opts = options(args, '--only', '--except')
        sys.exit(0 if unchanged(*args, only=opts['--only'], exclude=opts['--except']) else 1)
    sys.exit(__doc__)


if __name__ == '__main__':
    main()
