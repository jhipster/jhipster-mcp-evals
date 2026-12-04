#!/usr/bin/env python3
"""Run a jhipster-mcp prompt with Claude Code several times, then check what each run built.

For each trial: make an empty workspace, run the eval's setup (such as generating the app a prompt changes),
get the prompt's text from the server under test, run it with `claude -p` and only that MCP server attached,
then check the tool calls Claude made and run the eval's checks in the workspace. Results go to
runs/<eval>/<time>/ as results.json and report.md.

Claude Code runs with its own empty config directory, so your CLAUDE.md, memory, settings, and other MCP
servers don't help (or hurt) the prompt. It signs in with your own credentials: ANTHROPIC_API_KEY or
CLAUDE_CODE_OAUTH_TOKEN from the environment, or (on macOS) a token in the keychain item "jhipster-mcp-evals".

usage: run.py <eval> [<eval> ...] [--trials N] [--model M] [--judge-model M] [--server <jhipster-mcp checkout>] [--reference <dir> [--before <dir>]]
       <eval> can be a name, a pattern like 'flickr2-*', or all. With more than one, they run one after another
       and runs/summary-<time>.md gets a table of every eval's pass rate and cost.
       --reference skips Claude and runs the checks against an existing workspace, to test the checks.
       --before is that workspace as setup left it, for checks that compare against the snapshot (`unchanged`).
"""
import argparse
import fnmatch
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = Path(os.environ.get('TMPDIR', '/tmp')) / 'jhipster-mcp-evals'
PACKAGE = 'jhipster-mcp@1.0.0'
TOOLS = ['mcp__jhipster', 'ListMcpResourcesTool', 'ReadMcpResourceTool', 'Read', 'Glob', 'Grep', 'Write', 'Edit',
         'Bash(ls:*)', 'Bash(cat:*)', 'Bash(mkdir:*)', 'Bash(find:*)']


def credentials():
    for name in ('ANTHROPIC_API_KEY', 'CLAUDE_CODE_OAUTH_TOKEN'):
        if os.environ.get(name):
            return name, os.environ[name]
    if platform.system() == 'Darwin':
        r = subprocess.run(['security', 'find-generic-password', '-s', 'jhipster-mcp-evals', '-w'],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return 'CLAUDE_CODE_OAUTH_TOKEN', r.stdout.strip()
    return None, None


def server_command(args):
    if args.server:
        return ['node', str(Path(args.server).resolve() / 'dist' / 'index.js')]
    return ['npx', '-y', PACKAGE]


def server_label(args):
    if args.baseline:
        return 'none: baseline run with the jhipster CLI and no MCP server (--baseline)'
    if not args.server:
        return PACKAGE
    git = ['git', '-C', args.server]
    branch = subprocess.run([*git, 'rev-parse', '--abbrev-ref', 'HEAD'], capture_output=True, text=True).stdout.strip()
    commit = subprocess.run([*git, 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = ' with uncommitted changes' if subprocess.run([*git, 'status', '--porcelain'], capture_output=True,
                                                          text=True).stdout.strip() else ''
    return f'{args.server} ({branch} @ {commit}{dirty})'


def run(cmd, cwd, log, timeout, env=None):
    started = time.time()
    with open(log, 'w') as out:
        try:
            r = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), stdin=subprocess.DEVNULL, stdout=out,
                               stderr=subprocess.STDOUT, timeout=timeout, env=env)
            code = r.returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    return {'exit': code, 'passed': code == 0, 'seconds': round(time.time() - started), 'log': log.name}


def fill(value, values):
    if isinstance(value, str):
        return value.format(**values)
    if isinstance(value, list):
        return [fill(v, values) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, values) for k, v in value.items()}
    return value


def render(ev, workspace, args):
    if 'request' in ev:
        return ev['request'].format(workspace=workspace)
    prompt_args = fill(ev.get('args', {}), {'workspace': workspace})
    r = subprocess.run(['node', str(ROOT / 'render-prompt.mjs'), json.dumps(server_command(args)), ev['prompt'],
                        json.dumps(prompt_args)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        sys.exit(f"Couldn't get the {ev['prompt']} prompt from {server_label(args)}:\n{r.stderr.strip()}")
    return r.stdout


def isolated(args, config):
    """The environment and extra flags for a Claude Code session that doesn't load your config."""
    env = dict(os.environ)
    if args.inherit_config:
        return env, ['--setting-sources', 'project']
    config.mkdir(parents=True)
    env['CLAUDE_CONFIG_DIR'] = str(config)
    env.pop('ANTHROPIC_API_KEY', None)
    env.pop('CLAUDE_CODE_OAUTH_TOKEN', None)
    env[args.credential[0]] = args.credential[1]
    return env, []


def claude(prompt, workspace, out, args):
    mcp = out / 'mcp.json'
    cmd = server_command(args)
    servers = {} if args.baseline else {'jhipster': {'command': cmd[0], 'args': cmd[1:]}}
    mcp.write_text(json.dumps({'mcpServers': servers}))
    config = WORK / 'claude-config' / out.relative_to(ROOT / 'runs')
    env, extra = isolated(args, config)
    cmd = ['claude', '-p', prompt, '--output-format', 'stream-json', '--verbose', '--model', args.model,
           '--permission-mode', 'acceptEdits', '--allowedTools', *TOOLS, *(['Bash(jhipster:*)'] if args.baseline else []), '--mcp-config', str(mcp),
           '--strict-mcp-config', '--no-session-persistence', '--max-budget-usd', str(args.max_budget_usd)]
    r = run(cmd + extra, workspace, out / 'claude.jsonl', args.timeout_minutes * 60, env)
    shutil.rmtree(config, ignore_errors=True)
    return {'exit': r['exit'], 'seconds': r['seconds'], **transcript(out / 'claude.jsonl')}


def transcript(path):
    """Read Claude's stream-json output: its tool calls (and which ones failed), the model the session started with (Claude Code resolves aliases like sonnet), the models
    that answered on the main thread, and the final result."""
    result = {'tool_calls': [], 'session_model': None, 'models': []}
    calls = {}
    for line in path.read_text().splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        content = event.get('message', {}).get('content', []) if isinstance(event.get('message'), dict) else []
        if event.get('type') == 'system' and event.get('subtype') == 'init':
            result['session_model'] = event.get('model')
        elif event.get('type') == 'assistant':
            model = event['message'].get('model') if isinstance(event.get('message'), dict) else None
            # Subagents can use other models, and Claude Code writes some messages itself as <synthetic>.
            if not event.get('parent_tool_use_id') and model and model != '<synthetic>' \
                    and model not in result['models']:
                result['models'].append(model)
            for block in content:
                if block.get('type') == 'tool_use':
                    call = {'name': block['name'], 'input': block.get('input', {}), 'failed': False}
                    calls[block.get('id')] = call
                    result['tool_calls'].append(call)
        elif event.get('type') == 'user' and isinstance(content, list):
            for block in content:
                if block.get('type') == 'tool_result' and block.get('tool_use_id') in calls:
                    call = calls[block['tool_use_id']]
                    call['failed'] = bool(block.get('is_error'))
                    text = block.get('content')
                    if isinstance(text, list):
                        text = '\n'.join(b.get('text', '') for b in text if isinstance(b, dict))
                    call['result'] = str(text or '')[:2000]  # enough for the judge to see what the tool did
        elif event.get('type') == 'result':
            result.update(turns=event.get('num_turns'), cost_usd=event.get('total_cost_usd'),
                          error=event.get('is_error'), answer=(event.get('result') or '')[-3000:],
                          denied=[d.get('tool_name') for d in event.get('permission_denials', [])])
            # modelUsage covers the whole session, subagents included. Input counts cache reads and writes too.
            usage = (event.get('modelUsage') or {}).values()
            result.update(input_tokens=sum(u.get('inputTokens', 0) + u.get('cacheReadInputTokens', 0)
                                           + u.get('cacheCreationInputTokens', 0) for u in usage),
                          output_tokens=sum(u.get('outputTokens', 0) for u in usage))
    return result


def wrong_model(c):
    """An endpoint can answer with a model other than the one asked for. Results must not be filed under the wrong
    model's name, so say what answered instead, or None when every answer came from the requested model."""
    others = [m for m in c['models'] if c['session_model'] and m != c['session_model']]
    if others:
        return f"Claude Code asked for {c['session_model']}, but {', '.join(others)} answered, so this trial doesn't count"
    return None


JUDGE_SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['score', 'reason', 'suggestion', 'server_suggestion'],
    'properties': {'score': {'type': 'integer', 'minimum': 1, 'maximum': 5},
                   'reason': {'type': 'string', 'description': 'one sentence'},
                   'suggestion': {'type': 'string', 'description': 'the one change that would most improve the answer'},
                   'server_suggestion': {'type': 'string', 'description': 'the one change to jhipster-mcp that would most '
                                         'improve this outcome, or "none"'}},
}


def tool_summary(calls, limit=20000):
    """The trial's tool calls for the judge: each call's input, and what it returned or the error it gave."""
    lines = []
    for i, c in enumerate(calls, 1):
        status = 'ERROR' if c.get('failed') else 'ok'
        lines.append(f"{i}. {c['name']} {json.dumps(c.get('input', {}))[:500]} -> {status}\n{c.get('result', '')}")
    text = '\n\n'.join(lines)
    return text if len(text) <= limit else text[:limit] + '\n…(cut)'


def judge(spec, request, answer, calls, values, out, args):
    """Grade Claude's answer in a separate session that never saw the trial, has no tools, and gets only the request,
    the answer, the eval's criteria, and a reference such as the real list of changes. A score of 3 or more passes."""
    model = args.judge_model or args.model
    reference = ''
    if spec.get('reference'):
        path = Path(fill(spec['reference'], values))
        if not path.exists():
            return {'model': model, 'passed': False, 'error': f"the judge's reference {path} is missing, so it didn't run"}
        reference = f'\n<reference>\n{path.read_text()}\n</reference>\n'
    prompt = f"""You are grading an AI coding agent's final answer to a developer's request. The agent worked through \
jhipster-mcp, an MCP server whose tools run JHipster. You also see the tool calls it made and what they returned, \
so you can tell whether a problem came from the agent or from the server.\
{' The reference is ground truth: trust it over the answer and the tool results.' if reference else ''}

<request>
{request.strip()}
</request>

<answer>
{answer.strip() or '(the agent gave no answer)'}
</answer>

<tool_calls>
{tool_summary(calls) or '(none)'}
</tool_calls>
{reference}
<criteria>
{spec['criteria'].strip()}
</criteria>

Score the answer from 1 to 5 against the criteria. Give the reason in one sentence, and suggest the one change that \
would most improve the answer. Then give the one change to jhipster-mcp (a tool's behavior, its output, its \
description, or a prompt) that would most improve this outcome, based on what the tool calls show. Name the tool. If \
the server did its part well, say "none" rather than inventing something."""
    env, extra = isolated(args, WORK / 'claude-config' / (str(out.relative_to(ROOT / 'runs')) + '-judge'))
    cmd = ['claude', '-p', prompt, '--model', model, '--tools', '', '--output-format', 'json',
           '--json-schema', json.dumps(JUDGE_SCHEMA), '--strict-mcp-config', '--no-session-persistence',
           '--max-budget-usd', '1', *extra]
    r = run(cmd, out, out / 'judge.json', 600, env)
    shutil.rmtree(WORK / 'claude-config' / (str(out.relative_to(ROOT / 'runs')) + '-judge'), ignore_errors=True)
    result = {'model': model, 'passed': False}
    try:
        reply = json.loads(next(line for line in reversed((out / 'judge.json').read_text().splitlines())
                                if line.startswith('{')))
    except (StopIteration, json.JSONDecodeError):
        return {**result, 'error': f"the judge didn't return JSON (exit {r['exit']}, see {out.name}/judge.json)"}
    verdict = reply.get('structured_output') or {}
    result['cost_usd'] = reply.get('total_cost_usd')
    if not isinstance(verdict.get('score'), int) or not 1 <= verdict['score'] <= 5:
        return {**result, 'error': f"the judge returned no score ({(reply.get('result') or '')[:300]})"}
    return {**result, **{k: verdict.get(k) for k in ('score', 'reason', 'suggestion', 'server_suggestion')},
            'passed': verdict['score'] >= 3}


def matches(call, step):
    """A step names a tool (or a list of alternatives) and input values to expect. Failed calls don't count."""
    names = step['tool'] if isinstance(step['tool'], list) else [step['tool']]
    if call.get('failed') or not any(call['name'] in (n, f'mcp__jhipster__{n}') for n in names):
        return False
    for key, want in step.get('input', {}).items():
        have = call['input'].get(key)
        if isinstance(want, str) and isinstance(have, str):
            if not have.startswith(want):
                return False
        elif have != want:
            return False
    return True


def process(steps, calls):
    """Each step must happen, in this order, though other tool calls may come between them. A step with max_calls
    is a budget instead: it passes when the trial made at most that many calls to its tools."""
    results, i = [], 0
    for step in steps:
        if 'max_calls' in step:  # a budget: at most N calls to these tools, failed ones included, previews (dryRun) not
            names = step['tool'] if isinstance(step['tool'], list) else [step['tool']]
            used = sum(any(c['name'] in (n, f'mcp__jhipster__{n}') for n in names) and not c['input'].get('dryRun')
                       for c in calls)
            results.append({'name': step['name'], 'passed': used <= step['max_calls'], 'used': used})
            continue
        found = next((j for j in range(i, len(calls)) if matches(calls[j], step)), None)
        results.append({'name': step['name'], 'passed': found is not None})
        if found is not None:
            i = found + 1
    return results


def trial(ev, ev_dir, args, out):
    out.mkdir(parents=True)
    if args.reference:
        workspace, result = Path(args.reference).resolve(), {'reference': args.reference}
        if args.before:
            run(['python3', str(ROOT / 'check.py'), 'snapshot', str(Path(args.before).resolve()),
                 str(out / 'before.json')], workspace, out / 'snapshot.log', 600)
    else:
        workspace = WORK / out.relative_to(ROOT / 'runs')
        workspace.mkdir(parents=True)
        values = {'workspace': workspace, 'eval': ev_dir, 'check': f"python3 {ROOT / 'check.py'}"}
        result = {'workspace': str(workspace), 'setup': []}
        for i, c in enumerate(ev.get('setup', [])):
            s = run(fill(c, values), workspace, out / f'setup-{i + 1}.log', 1800)
            result['setup'].append(s)
            if not s['passed']:
                result.update(passed=False, error=f"setup failed: `{c}` ({s['log']})")
                return result
        run(['python3', str(ROOT / 'check.py'), 'snapshot', str(workspace), str(out / 'before.json')], workspace,
            out / 'snapshot.log', 600)
        request = render(ev, workspace, args)
        result['claude'] = claude(request, workspace, out, args)
        (out / 'answer.txt').write_text(result['claude'].get('answer', ''))
        if mismatch := wrong_model(result['claude']):
            result.update(passed=False, error=mismatch)
            return result
        if not args.baseline:
            result['process'] = process(ev.get('process', []), result['claude']['tool_calls'])
    values = {'workspace': workspace, 'eval': ev_dir, 'out': out, 'check': f"python3 {ROOT / 'check.py'}"}
    result['checks'] = []
    for i, c in enumerate(ev['checks']):
        r = run(fill(c['run'], values), workspace, out / f'check-{i + 1}.log', c.get('timeout_minutes', 30) * 60)
        result['checks'].append({'name': c['name'], **r})
    if ev.get('judge') and not args.reference:
        result['judge'] = judge(ev['judge'], request, result['claude'].get('answer', ''),
                                result['claude']['tool_calls'], values, out, args)
    result['passed'] = (result.get('judge', {}).get('passed', True)
                        and all(p['passed'] for p in result.get('process', []))
                        and all(c['passed'] for c in result['checks']))
    return result


def tool_version(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return (r.stdout.strip() or r.stderr.strip()).splitlines()[-1 if r.stdout.strip() else 0]
    except (OSError, IndexError, subprocess.TimeoutExpired):
        return 'not found'


def tokens(n):
    if n is None:
        return '?'
    return f'{n / 1e6:.1f}M' if n >= 1e6 else f'{n / 1e3:.0f}k' if n >= 1e3 else str(n)


def cell(passed):
    return 'pass' if passed else '**FAIL**'


def report(name, ev, results, args, path, started):
    n, passed = len(results), sum(r['passed'] for r in results)
    lines = [f'# {name}: {passed}/{n} trials passed', '',
             ev['use_case'], '']
    if not args.reference:
        config = ('your own Claude Code sign-in (--inherit-config)' if args.inherit_config
                  else 'a clean Claude Code config')
        attached = 'the jhipster CLI and no MCP servers' if args.baseline else 'only jhipster-mcp attached'
        answered = sorted({m for r in results for m in r.get('claude', {}).get('models', [])})
        lines += [f'- Model: {args.model}, with {config} and {attached}',
                  f"- Answered by: {', '.join(answered) or 'no model (Claude made no replies)'}",
                  f'- Server: {server_label(args)}']
        if ev.get('judge'):
            lines.append(f"- Judge: {args.judge_model or args.model}, which grades Claude's answer from 1 to 5 (3 passes)")
    lines += [f"- JHipster {tool_version(['jhipster', '--version'])}, Node {tool_version(['node', '--version'])}, "
              f"{tool_version(['java', '-version'])}",
              f"- Run {started:%Y-%m-%d %H:%M}", '']
    rows = [(f"Step: {s['name']}", [r['process'][i]['passed'] if r.get('process') else None for r in results])
            for i, s in enumerate(ev.get('process', []))]
    rows += [(f"Check: {c['name']}", [r['checks'][i]['passed'] if len(r.get('checks', [])) > i else None
                                      for r in results]) for i, c in enumerate(ev['checks'])]
    lines += ['| | ' + ' | '.join(f'Trial {i}' for i in range(1, n + 1)) + ' | Pass rate |',
              '|---|' + '---|' * (n + 1)]
    for label, cells in rows:
        ran = [c for c in cells if c is not None]
        if ran:
            lines.append(f'| {label} | ' + ' | '.join('–' if c is None else cell(c) for c in cells) +
                         f' | {sum(ran)}/{len(ran)} |')
    judged = [r['judge'] for r in results if r.get('judge')]
    if judged:
        lines.append(f"| Judge: {ev['judge']['name']} | " + ' | '.join(
            f"{cell(r['judge']['passed'])} ({r['judge'].get('score', 'no score')})" if r.get('judge') else '–'
            for r in results) + f" | {sum(j['passed'] for j in judged)}/{len(judged)} |")
    if not args.reference:
        def cost(r):  # Claude's trial plus the judge's grading
            return (r['claude'].get('cost_usd') or 0) + (r.get('judge', {}).get('cost_usd') or 0)
        costs = [cost(r) for r in results if r.get('claude')]
        secs = [r['claude']['seconds'] for r in results if r.get('claude')]
        lines.append('| Claude time | ' + ' | '.join(f"{r['claude']['seconds']}s" if r.get('claude') else '–'
                                                     for r in results) + f' | avg {sum(secs) // max(len(secs), 1)}s |')
        lines.append('| Tokens (in / out) | ' + ' | '.join(
            f"{tokens(r['claude'].get('input_tokens'))} / {tokens(r['claude'].get('output_tokens'))}"
            if r.get('claude') else '–' for r in results) + ' | total ' +
            f"{tokens(sum(r['claude'].get('input_tokens') or 0 for r in results if r.get('claude')))} / "
            f"{tokens(sum(r['claude'].get('output_tokens') or 0 for r in results if r.get('claude')))} |")
        lines.append('| Cost | ' + ' | '.join(f"${cost(r):.2f}" if r.get('claude') else '–'
                                              for r in results) + f' | total ${sum(costs):.2f} |')
    if judged:
        lines += ['', '## Judge', '']
        for i, r in enumerate(results, 1):
            j = r.get('judge')
            if j and j.get('error'):
                lines.append(f"- Trial {i}: {j['error']}")
            elif j:
                lines.append(f"- Trial {i}, {j['score']}/5: {j['reason']} Suggestion: {j['suggestion']}")
        ideas = {}
        for i, r in enumerate(results, 1):
            idea = (r.get('judge', {}).get('server_suggestion') or '').strip()
            if idea and idea.lower().rstrip('.') != 'none':
                ideas.setdefault(idea, []).append(str(i))
        if ideas:
            lines += ['', '## Suggestions for jhipster-mcp', '']
            lines += [f"- Trial{'s' if len(t) > 1 else ''} {', '.join(t)}: {idea}" for idea, t in ideas.items()]
    failures = [(i, r) for i, r in enumerate(results, 1) if not r['passed']]
    if failures:
        lines += ['', '## Failures', '']
    for i, r in failures:
        lines += [f'### Trial {i}', '']
        if r.get('error'):
            lines.append(f"- {r['error']}")
        lines += [f"- Missing step: {p['name']}" for p in r.get('process', []) if not p['passed']]
        lines += [f"- Failed check: {c['name']} (exit {c['exit']}, see trial-{i}/{c['log']})"
                  for c in r.get('checks', []) if not c['passed']]
        if r.get('judge') and not r['judge']['passed']:
            lines.append(f"- The judge failed the answer: {r['judge'].get('error') or str(r['judge']['score']) + '/5'}")
        c = r.get('claude', {})
        if c.get('denied'):
            lines.append(f"- Tools Claude was refused: {', '.join(sorted(set(c['denied'])))}")
        failed = [t['name'].removeprefix('mcp__jhipster__') for t in c.get('tool_calls', []) if t.get('failed')]
        if failed:
            lines.append(f"- Tool calls that returned an error: {', '.join(failed)}")
        if c.get('answer'):
            lines += ['', 'Claude\'s last message:', '', '> ' + c['answer'].strip().replace('\n', '\n> ')]
        lines.append('')
    lines += ['', f'Logs, tool calls, and workspaces for each trial: `{path.parent}`']
    path.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def run_eval(name, args):
    """Run one eval's trials and write its report. Returns the eval's line for a summary of several."""
    ev_dir = ROOT / 'evals' / name
    ev = tomllib.loads((ev_dir / 'eval.toml').read_text())
    if any('{check} matches' in c['run'] for c in ev['checks']):
        r = subprocess.run(['python3', str(ROOT / 'check.py'), 'expected', str(ev_dir)], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f"Couldn't generate the expected apps from {ev_dir / 'expected.jdl'}:\n{(r.stdout + r.stderr)[-2000:]}")
    started = datetime.now()
    base = ROOT / 'runs' / name / (started.strftime('%Y%m%d-%H%M%S') + ('-reference' if args.reference else '')
                                   + ('-baseline' if args.baseline else ''))
    while base.exists():  # two runs of one eval started in the same second
        base = base.with_name(base.name + '-' + str(os.getpid()))
    results = []
    for i in range(1, args.trials + 1):
        print(f'{name}: trial {i}/{args.trials}...', flush=True)
        results.append(trial(ev, ev_dir, args, base / f'trial-{i}'))
        (base / 'results.json').write_text(json.dumps(results, indent=2, default=str))
    report(name, ev, results, args, base / 'report.md', started)
    return {'eval': name, 'passed': sum(r['passed'] for r in results), 'trials': len(results),
            'cost_usd': sum((r.get('claude', {}).get('cost_usd') or 0) + (r.get('judge', {}).get('cost_usd') or 0)
                            for r in results),
            'report': str((base / 'report.md').relative_to(ROOT))}


def select(patterns):
    """Eval names from names, patterns like flickr2-*, or all."""
    names = sorted(d.name for d in (ROOT / 'evals').iterdir() if (d / 'eval.toml').exists())
    chosen = []
    for pattern in patterns:
        found = names if pattern == 'all' else fnmatch.filter(names, pattern)
        if not found:
            sys.exit(f"No eval matches {pattern}. Choose from: {', '.join(names)}, or all.")
        chosen += [n for n in found if n not in chosen]
    return chosen


def summary(rows, args, started, show=False):
    passed = sum(r.get('passed', 0) for r in rows)
    trials = sum(r.get('trials', 0) for r in rows)
    lines = [f'# {len(rows)} evals: {passed}/{trials} trials passed', '',
             f'- Model: {args.model}, server: {server_label(args)}', f"- Run {started:%Y-%m-%d %H:%M}", '',
             '| Eval | Passed | Cost | Report |', '|---|---|---|---|']
    for r in rows:
        if r.get('error'):
            lines.append(f"| {r['eval']} | **didn't run**: {r['error']} | – | – |")
        else:
            mark = '' if r['passed'] == r['trials'] else '**'
            lines.append(f"| {r['eval']} | {mark}{r['passed']}/{r['trials']}{mark} | ${r['cost_usd']:.2f} | "
                         f"[report]({Path(r['report']).relative_to('runs')}) |")
    lines.append(f"| Total | {passed}/{trials} | ${sum(r.get('cost_usd', 0) for r in rows):.2f} | |")
    path = ROOT / 'runs' / f"summary-{started:%Y%m%d-%H%M%S}.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text('\n'.join(lines) + '\n')
    if show:
        print('\n' + '\n'.join(lines) + f'\n\nSummary: {path}')


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('eval', nargs='+', help="eval names, patterns like 'flickr2-*', or all")
    p.add_argument('--trials', type=int, default=5)
    p.add_argument('--model', default='claude-sonnet-5-5')
    p.add_argument('--judge-model', help="for evals with a [judge]: the model that grades Claude's answer (default: --model)")
    p.add_argument('--baseline', action='store_true',
                   help='no MCP server: Claude gets the jhipster CLI instead, to measure what jhipster-mcp adds')
    p.add_argument('--server', help='a local jhipster-mcp checkout (built with npm run build) instead of ' + PACKAGE)
    p.add_argument('--max-budget-usd', type=float, default=10, help='per trial')
    p.add_argument('--timeout-minutes', type=int, default=60, help='for Claude, per trial')
    p.add_argument('--inherit-config', action='store_true',
                   help="use your signed-in Claude Code instead of a token (your user settings aren't loaded)")
    p.add_argument('--jhipster-bin', help='a directory with the jhipster to use, put first on PATH (e.g. to test a generator branch)')
    p.add_argument('--reference')
    p.add_argument('--before', help='with --reference: the workspace before the change, snapshotted for `unchanged` checks')
    args = p.parse_args()
    # JHipster's test databases ask Testcontainers to reuse containers. Turn that off so trials don't share a database.
    os.environ['TESTCONTAINERS_REUSE_ENABLE'] = 'false'
    if args.jhipster_bin:
        os.environ['PATH'] = str(Path(args.jhipster_bin).resolve()) + os.pathsep + os.environ['PATH']
    names = select(args.eval)
    if args.reference and len(names) > 1:
        sys.exit('--reference checks one workspace, so give it one eval.')
    if args.server and not (Path(args.server) / 'dist' / 'index.js').exists():
        sys.exit(f'{args.server}/dist/index.js is missing. Run `npm run build` in {args.server} first.')
    if args.reference:
        args.trials = 1
    elif not args.inherit_config:
        args.credential = credentials()
        if not args.credential[0]:
            sys.exit('No Claude credentials. Set ANTHROPIC_API_KEY, or run `claude setup-token` and set '
                     'CLAUDE_CODE_OAUTH_TOKEN\n(on macOS you can store the token with '
                     '`security add-generic-password -a "$USER" -s jhipster-mcp-evals -w`),\n'
                     'or pass --inherit-config to use your signed-in Claude Code.')
    if len(names) == 1:
        row = run_eval(names[0], args)
        sys.exit(0 if row['passed'] == row['trials'] else 1)
    started, rows = datetime.now(), []
    print(f"Running {len(names)} evals, {args.trials} trial{'s' if args.trials > 1 else ''} each: {', '.join(names)}",
          flush=True)
    for name in names:
        try:
            rows.append(run_eval(name, args))
        except SystemExit as e:  # one eval's setup can fail without stopping the others
            rows.append({'eval': name, 'error': str(e.code).splitlines()[0].rstrip(':') + ' (see the output above)'})
        summary(rows, args, started)  # rewritten after each eval, so a long run can be checked as it goes
    summary(rows, args, started, show=True)
    sys.exit(0 if all(r.get('trials') and r['passed'] == r['trials'] for r in rows) else 1)

if __name__ == '__main__':
    main()
