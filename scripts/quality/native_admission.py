"""HP-95. GitHub enforces merge rules. Only a passing evaluation for this push counts.

The isolated rules job reads the historical decision. The transport reconstructs
the same live evidence before accessing SSH settings. No check or approval writes.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import candidate_receipt as receipt
import staging_admission as gate
from pr_candidate import positive
from staging_admission import require, sha, timestamp

DRY = 'verify-native-v1'
LIVE = 'native-rules-v1'
APP_ID = 6445250
REF = 'refs/heads/develop'
REQUIRED = {'pull_request', 'required_status_checks', 'code_scanning'}
CHECKS = gate.QUALITY_JOBS | {'Deterministic dependency audit', 'candidate / Verify CodeQL candidate'}


def number(value):
    require(re.fullmatch('[1-9][0-9]{0,18}', value or ''))
    return int(value)


def rules(api, ruleset, merged_at):
    """Match the active repository policy, not a similarly named ruleset."""
    rule = api.get(f'rulesets/{ruleset}')
    require(rule['id'] == ruleset and rule['target'] == 'branch' and rule['enforcement'] == 'active')
    require(rule['source_type'] == 'Repository' and rule['source'] == gate.REPOSITORY)
    require(rule['conditions']['ref_name'] == {'include': [REF], 'exclude': []})
    # GitHub may omit the bypass list for a read-only principal. Require the
    # actual per-push evaluation below even if that list is returned empty.
    require('bypass_actors' not in rule or rule['bypass_actors'] == [])
    require(timestamp(rule['updated_at']) < merged_at)

    def params(kind):
        return receipt.one([r['parameters'] for r in rule['rules'] if r['type'] == kind])

    pr = params('pull_request')
    require(positive(pr['required_approving_review_count']) and pr['dismiss_stale_reviews_on_push'] is True)
    require(pr['required_review_thread_resolution'] is True)
    status = params('required_status_checks')
    require(status['strict_required_status_checks_policy'] is True)
    for name in CHECKS:
        check = receipt.one([c for c in status['required_status_checks'] if c['context'] == name])
        require(check['integration_id'] == 15368)
    codeql = receipt.one([c for c in params('code_scanning')['code_scanning_tools'] if c['tool'] == 'CodeQL'])
    require(codeql['alerts_threshold'] == 'all' and codeql['security_alerts_threshold'] == 'all')
    return rule['updated_at']


def enforce_merge(audit, ruleset, base, expected):
    """Use the isolated App token only for the historical rule evaluations."""
    suites = audit.collection('rulesets/rule-suites?ref=refs%2Fheads%2Fdevelop&time_period=day')
    suite = receipt.one([s for s in suites if s['after_sha'] == expected and s['ref'] == REF])
    row = audit.get('rulesets/rule-suites/' + str(positive(suite['id'])))
    for item in (suite, row):
        require(item['repository_id'] == gate.REPOSITORY_ID and item['ref'] == REF)
        require(item['before_sha'] == base and item['after_sha'] == expected)
        require(item['actor_id'] == gate.OWNER['id'] and item['result'] == 'pass')
    require(row['id'] == suite['id'])
    passed = []
    for evaluation in row['rule_evaluations']:
        if evaluation['enforcement'] != 'active':
            continue
        require(evaluation['result'] == 'pass')
        source = evaluation['rule_source']
        if source['type'] == 'ruleset' and source['id'] == ruleset:
            passed.append(evaluation['rule_type'])
    require(all(passed.count(kind) == 1 for kind in REQUIRED))
    return row['id']


def controls(api, revision):
    """Compare root entries. Each directory SHA covers its entire subtree."""
    tree = api.get('git/trees/' + sha(revision))
    require(tree['truncated'] is False)
    paths = {i['path']: (i['type'], i['mode'], sha(i['sha'])) for i in tree['tree']}
    require(len(paths) == len(tree['tree']) and all('/' not in path for path in paths))
    require({'.github', '.security', 'scripts', 'e2e', 'e2e-staging', 'package.json',
             'package-lock.json', 'playwright.config.ts', 'playwright.staging.config.ts'} <= paths.keys())
    for allowed in ('src', 'public'):
        require(paths.pop(allowed, ())[:2] == ('tree', '040000'))
    return paths


def independent_review(api, pr, reviewer, finished, cutoff):
    require(positive(pr['user']['id']) != reviewer)
    reviews = api.collection(f"pulls/{positive(pr['number'])}/reviews")
    current = [r for r in reviews if r['commit_id'] == pr['head']['sha']]
    require(all(r['state'] in ('COMMENTED', 'APPROVED') for r in current))
    selected = receipt.one([r for r in current if r['user']['id'] == reviewer and r['state'] == 'APPROVED'])
    require(selected['user']['type'] in ('Bot', 'User'))
    # Equal second-resolution timestamps cannot establish the required order.
    require(finished < timestamp(selected['submitted_at']) < cutoff)
    return positive(selected['id'])


def push_checks(api, expected, run_id, *, rechecking):
    run = api.get(f'actions/runs/{run_id}')
    gate.run_identity(run, expected, gate.DEPLOY, 'push', 'develop')
    require(run['id'] == run_id and run['run_attempt'] == 1 and run['status'] == 'in_progress')
    gate.owner(run['actor'])
    gate.owner(run['triggering_actor'])
    names = gate.QUALITY_JOBS | ({'admission'} if rechecking else set())
    jobs = gate.jobs_succeeded(api, run, expected, names)
    security = gate.successful_run(api, expected, gate.SECURITY, 'push', 'develop',
                                   gate.SECURITY_JOBS, wait=True)
    require(security['run_attempt'] == 1)
    return {'run': run_id, 'validation': positive(jobs['validation / Frontend quality gate']['id']),
            'security': security['id']}


def snapshot(api, expected, env, event, *, audit=None, report=lambda _: None):
    """Bind the owner-approved policy, signed merge, CI, rules and current review."""
    report('Checking protected push and deployment settings')
    mode = env[gate.SWITCH]
    require(mode in ((DRY, LIVE) if audit is not None else (LIVE,)))
    require(not env.get('HP93_APPROVED_HEAD') and env['GITHUB_RUN_ATTEMPT'] == '1')
    require(not env.get('RUNNER_DEBUG') and env['GITHUB_ACTOR_ID'] == str(gate.OWNER['id']))
    gate.push_context(expected, env, event)
    policy = receipt.Policy(env['HP95_POLICY_SHA'], number(env['HP95_REVIEWER_ID']), APP_ID)
    ruleset = number(env['HP95_RULESET_ID'])
    gate.current_branch(api, expected)
    report('Checking develop validation and security jobs')
    push = push_checks(api, expected, number(env['GITHUB_RUN_ID']), rechecking=audit is None)
    report('Checking signed owner merge, parent commits and pinned controls')
    pr, published = gate.merged_identity(api, expected, event)
    cutoff = timestamp(pr['merged_at'])
    base = event['before']
    # The reviewed head must contain the actual base. No manual digest in the
    # review text, and no reuse of a review for a different combined tree.
    head = pr['head']['sha']
    comparison = api.get(f'compare/{base}...{head}?per_page=1')
    require(comparison['status'] == 'ahead' and comparison['merge_base_commit']['sha'] == base)
    require(controls(api, policy.revision) == controls(api, base) == controls(api, expected))
    report('Matching both PR workflows, CodeQL analysis and merged tree')
    data, finished = receipt.candidate(api, pr, policy, cutoff)
    require(gate.merge_tree(published, expected, pr) == data['tree'])
    require(api.get('commits/' + head)['commit']['tree']['sha'] == data['tree'])
    if audit is not None:
        report('Checking the applied GitHub rules for this push')
        enforce_merge(audit, ruleset, base, expected)
    report('Checking the active develop ruleset')
    data.update(mode=mode, source=expected, push=push, ruleset=ruleset,
                rulesUpdated=rules(api, ruleset, cutoff))
    report('Checking independent approval of this exact commit after CI')
    data['reviewId'] = independent_review(api, pr, policy.reviewer_id, finished, cutoff)
    report('Rechecking workflow state and current develop tip')
    require(api.get('actions/workflows/deploy-staging-vps.yml')['state'] == 'active')
    gate.current_branch(api, expected)
    return receipt.digest(receipt.encoded(data))


def inspect(expected, *, issuing=False):
    env = os.environ
    # Read the checkout identity without inheriting Actions, App or SSH credentials.
    checkout = subprocess.check_output(['/usr/bin/git', 'rev-parse', 'HEAD'], timeout=10,
                                       env={'PATH': '/usr/bin:/bin'}, stderr=subprocess.DEVNULL)
    require(checkout.decode().strip() == sha(env['HP95_POLICY_SHA'] if issuing else expected))
    event = json.loads(Path(env['GITHUB_EVENT_PATH']).read_bytes())
    api = gate.GitHub(env['GH_TOKEN'])
    audit = None
    if issuing:
        require(env['APP_SLUG'] == 'hp-admission-1146646574')
        audit = gate.GitHub(env['RULES_TOKEN'])
    deadline = time.monotonic() + 1200
    while True:
        try:
            return snapshot(api, expected, env, event, audit=audit, report=print)
        except gate.Pending:
            if not issuing or time.monotonic() >= deadline:
                raise
            time.sleep(20)


def recheck(expected):
    claimed = os.environ.get('HP95_RECEIPT', '')
    require(re.fullmatch('sha256:[0-9a-f]{64}', claimed))
    require(inspect(expected) == claimed)


def main():
    try:
        result = inspect(os.environ['GITHUB_SHA'], issuing=True)
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print('receipt=' + result, file=output)
        print('Verified merge, native rules, CI and independent review.')
    except Exception:
        print('BLOCKED. No verified staging decision for this merge.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
