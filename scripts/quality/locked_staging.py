"""Only the locked policy branch runs this controller.

The dispatch is an untrusted request. GitHub must show that this specific
push is waiting for this specific dispatch ID. Recompute the same admission
decision without secrets, with the rules reader, and before SSH.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import native_admission as native
import staging_admission as gate
from candidate_receipt import one
from pr_candidate import positive
from staging_admission import require, sha

DRY, LIVE = 'verify-locked-v1', 'locked-v1'
WORKFLOW = 'hp95-controller.yml'
BOT = 'github-actions[bot]'
DISPATCH = 'Dispatch HP95 controller'
ACTIVATION = 'Check staging authorization before requesting approval'


def controller(api, env, policy):
    branch = 'hp95-' + policy
    ref = 'refs/heads/' + branch
    require(env['GITHUB_REPOSITORY'] == gate.REPOSITORY and
            env['GITHUB_REPOSITORY_ID'] == str(gate.REPOSITORY_ID))
    require(env['GITHUB_EVENT_NAME'] == 'workflow_dispatch' and env['GITHUB_REF'] == ref)
    require(env['GITHUB_REF_PROTECTED'] == 'true' and env['GITHUB_RUN_ATTEMPT'] == '1')
    require(env['GITHUB_WORKFLOW_REF'] == f'{gate.REPOSITORY}/.github/workflows/{WORKFLOW}@{ref}')
    require(env['GITHUB_WORKFLOW_SHA'] == env['GITHUB_SHA'] == policy)
    require(env['GITHUB_ACTOR'] == env['GITHUB_TRIGGERING_ACTOR'] == BOT)
    require(env['GITHUB_ACTOR_ID'] == '41898282' and not env.get('RUNNER_DEBUG'))
    require(api.get('actions/workflows/' + WORKFLOW)['state'] == 'active')
    locked = api.get('branches/' + branch)
    require(locked['protected'] is True and locked['commit']['sha'] == policy)
    # This endpoint reports only active rules. An operator must also inspect
    # bypass lists with admin access before changing either environment.
    rules = api.get('rules/branches/' + branch)
    locks = set()
    for kind in ('creation', 'update', 'deletion'):
        rule = one([r for r in rules if r['type'] == kind and
                    r['ruleset_source_type'] == 'Repository' and r['ruleset_source'] == gate.REPOSITORY])
        locks.add(positive(rule['ruleset_id']))
        if kind == 'update':
            require(rule.get('parameters', {}).get('update_allows_fetch_and_merge', False) is False)
    lock_id = one(list(locks))
    lock = api.get(f'rulesets/{lock_id}')
    require(lock['id'] == lock_id and lock['target'] == 'branch' and lock['enforcement'] == 'active')
    require(lock['source_type'] == 'Repository' and lock['source'] == gate.REPOSITORY)
    require(lock['conditions']['ref_name'] == {'include': [ref], 'exclude': []})
    require('bypass_actors' not in lock or lock['bypass_actors'] == [])
    return native.number(env['GITHUB_RUN_ID'])


def binding(api, parent, child, source, mode):
    run = api.get(f'actions/runs/{parent}')
    gate.run_identity(run, source, gate.DEPLOY, 'push', 'develop')
    require(run['id'] == parent and run['run_attempt'] == 1 and run['status'] == 'in_progress')
    gate.owner(run['actor'])
    gate.owner(run['triggering_actor'])
    jobs = api.collection(f'actions/runs/{parent}/attempts/1/jobs', 'jobs')
    waiting = [job for job in jobs if job['name'].startswith('HP95 ')]
    if not waiting or (len(waiting) == 1 and waiting[0]['status'] in ('queued', 'waiting', 'pending')):
        raise gate.Pending('Waiting for dispatch acknowledgment')
    job = one(waiting)
    require(job['run_id'] == parent and job['head_sha'] == source and job['run_attempt'] == 1)
    require(job['status'] == 'in_progress' and job['conclusion'] is None)
    match = re.fullmatch(rf'HP95 {child} ([0-9a-f]{{40}}) {mode}', job['name'])
    require(match)
    return sha(match[1]), positive(job['id'])


def inspect_run(api, env, inputs, stage, *, audit=None, report=lambda _: None):
    mode = env[gate.SWITCH]
    require(mode in (LIVE, DRY) and not env.get('HP93_APPROVED_HEAD'))
    require(stage in ('guard', 'admission', 'deploy') and (stage == 'admission') == (audit is not None))
    require(stage != 'deploy' or mode == LIVE)
    require(set(inputs) == {'parent', 'source'})
    source, parent = sha(inputs['source']), native.number(inputs['parent'])
    policy, ruleset = sha(env['HP95_POLICY_SHA']), native.number(env['HP95_RULESET_ID'])
    child = controller(api, env, policy)
    require(source != policy and parent != child)
    report('Checking the original owner push and dispatch response')
    base, waiter = binding(api, parent, child, source, mode)
    gate.current_branch(api, source)
    push = native.push_checks(api, source, parent, rechecking=False, extra_jobs=(ACTIVATION, DISPATCH))
    push.update(controller=child, waiter=waiter)
    if stage == 'deploy':
        current = api.get(f'actions/runs/{child}')
        gate.run_identity(current, policy, '.github/workflows/' + WORKFLOW, 'workflow_dispatch', 'hp95-' + policy)
        require(current['id'] == child and current['run_attempt'] == 1 and current['status'] == 'in_progress')
        gate.jobs_succeeded(api, current, policy, {'guard', 'admission'})
    result = native.decision(api, source, base, policy, ruleset, mode, push, audit, report)
    require(controller(api, env, policy) == child)
    require(binding(api, parent, child, source, mode) == (base, waiter))
    gate.current_branch(api, source)
    if stage != 'guard':
        require(result == env['HP95_RECEIPT'])
    return result


def inspect(stage, expected):
    env = os.environ
    checkout = subprocess.check_output(['/usr/bin/git', 'rev-parse', 'HEAD'], timeout=10,
                                       env={'PATH': '/usr/bin:/bin'}, stderr=subprocess.DEVNULL)
    require(checkout.decode().strip() == sha(env['HP95_POLICY_SHA']))
    inputs = json.loads(Path(env['GITHUB_EVENT_PATH']).read_bytes())['inputs']
    require(sha(expected) == inputs['source'])
    api = gate.GitHub(env['GH_TOKEN'])
    audit = None
    if stage == 'admission':
        require(env['APP_SLUG'] == 'hp-admission-1146646574')
        audit = gate.GitHub(env['RULES_TOKEN'])
    deadline = time.monotonic() + 1200
    while True:
        try:
            return inspect_run(api, env, inputs, stage, audit=audit, report=print)
        except gate.Pending:
            if stage != 'guard' or time.monotonic() >= deadline:
                raise
            time.sleep(15)


def recheck(expected):
    inspect('deploy', expected)


def main():
    try:
        require(sys.argv[1:] in (['guard'], ['admission']))
        value = inspect(sys.argv[1], os.environ['EXPECTED_SHA'])
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print('receipt=' + value, file=output)
        print('Verified controller and owner merge for ' + os.environ['EXPECTED_SHA'])
    except Exception:
        print('BLOCKED. No verified controller decision.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
