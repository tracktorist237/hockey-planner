"""HP-95 fail-closed admission. Read-only GitHub token; no staging credentials.

Review links are procedural evidence, not proof of independent GitHub approval.
The human merger remains responsible for the linked exact-head review.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = 'tracktorist237/hockey-planner'
REPOSITORY_ID = 1146646574
OWNER = {'login': 'tracktorist237', 'id': 74918383, 'type': 'User'}
SWITCH = 'HP95_STAGING_AUTODEPLOY'
ENABLED = 'protected-develop-merged-pr-v1'
DEPLOY = '.github/workflows/deploy-staging-vps.yml'
VALIDATION = '.github/workflows/frontend-pr-checks.yml'
VALIDATE_CALL = '.github/workflows/validate.yml'
SECURITY = '.github/workflows/security-audit.yml'
SECURITY_CALL = '.github/workflows/pr-candidate.yml'
QUALITY_JOBS = {'validation / Frontend quality gate'}
SECURITY_JOBS = {'Deterministic dependency audit', 'CodeQL'}


class Blocked(ValueError):
    pass


class Pending(Blocked):
    """Only an absent/unfinished post-merge security run may be polled."""


class UnprovenPRBase(Blocked):
    """Mutable REST associations cannot attest the security comparison's base."""


def require(condition):
    if not condition:
        raise Blocked('Admission evidence missing or inconsistent')


def sha(value):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{40}', value) is not None)
    require(value != '0' * 40)
    return value


def canonical(repo):
    require(repo['full_name'] == REPOSITORY and repo['id'] == REPOSITORY_ID)


def owner(user):
    require(all(user.get(key) == value for key, value in OWNER.items()))


def timestamp(value):
    require(isinstance(value, str))
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise Blocked('Invalid evidence timestamp') from None
    require(parsed.tzinfo is not None)
    return parsed


class GitHub:
    def __init__(self, token):
        require(bool(token))
        self.token = token

    def get(self, path):
        # Paths are constructed here, never taken from API URLs or event input.
        request = Request('https://api.github.com/repos/' + REPOSITORY + '/' + path,
                          headers={'Authorization': 'Bearer ' + self.token,
                                   'Accept': 'application/vnd.github+json',
                                   'X-GitHub-Api-Version': '2022-11-28'})
        # Repository moves/redirects need a reviewed policy change; never forward
        # the job token to a redirected endpoint.
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            return json.load(response)

    def collection(self, path, key=None):
        rows = []
        # Bounded pagination; incomplete evidence is never accepted.
        for page in range(1, 11):
            result = self.get(path + ('&' if '?' in path else '?') + f'per_page=100&page={page}')
            batch = result[key] if key else result
            require(isinstance(batch, list))
            rows.extend(batch)
            if len(batch) < 100:
                return rows
        raise Blocked('Evidence pagination limit')


def context(expected, env, event):
    require(env.get(SWITCH) == ENABLED)
    push_context(expected, env, event)


def push_context(expected, env, event):
    """Common push identity. Callers must check their own explicit mode first."""
    sha(expected)
    require(env.get('GITHUB_REPOSITORY') == REPOSITORY)
    require(env.get('GITHUB_EVENT_NAME') == 'push')
    require(env.get('GITHUB_REF') == 'refs/heads/develop')
    require(env.get('GITHUB_REF_PROTECTED') == 'true')
    require(env.get('GITHUB_SHA') == expected)
    require(env.get('GITHUB_ACTOR') == OWNER['login'])
    require(env.get('GITHUB_TRIGGERING_ACTOR') == OWNER['login'])
    require(env.get('GITHUB_WORKFLOW_REF') == REPOSITORY + '/' + DEPLOY + '@refs/heads/develop')
    require(env.get('GITHUB_WORKFLOW_SHA') == expected)
    require(event['ref'] == 'refs/heads/develop' and event['after'] == expected)
    sha(event['before'])
    require(all(event.get(flag) is False for flag in ('forced', 'deleted', 'created')))
    canonical(event['repository'])
    owner(event['sender'])


def current_branch(api, expected):
    branch = api.get('branches/develop')
    require(branch['protected'] is True and branch['commit']['sha'] == expected)
    checks = branch['protection']['required_status_checks']
    require(checks['enforcement_level'] == 'everyone')
    require({'context': 'validation / Frontend quality gate', 'app_id': 15368} in checks['checks'])
    return checks['checks']


def review_record(body, head):
    records, fenced = [], False
    for line in (body or '').splitlines():
        if re.match(r'^\s*(`{3,}|~{3,})', line):
            fenced = not fenced
        elif not fenced and line.startswith('Independent-Review:'):
            records.append(line)
    require(len(records) == 1)
    match = re.fullmatch(r'Independent-Review: APPROVE ([0-9a-f]{40}) (https://[^\s<>]+)', records[0])
    require(match is not None and match[1] == head)


def merged_identity(api, expected, event):
    """Verify the actual GitHub merge independently of mutable PR description text."""
    commit = api.get('commits/' + expected)
    require(commit['sha'] == expected)
    require(commit['commit']['verification']['verified'] is True)
    require(commit['commit']['verification']['reason'] == 'valid')
    require(commit['committer']['login'] == 'web-flow' and commit['committer']['id'] == 19864447)
    candidates = [pr for pr in api.collection('commits/' + expected + '/pulls')
                  if pr['merge_commit_sha'] == expected and pr['base']['ref'] == 'develop']
    require(len(candidates) == 1)
    number = candidates[0]['number']
    require(type(number) is int and number > 0)
    pr = api.get(f'pulls/{number}')
    require(type(pr['id']) is int and pr['id'] > 0 and pr['number'] == number)
    require(pr['merged'] is True and pr['state'] == 'closed' and pr['draft'] is False)
    require(pr['merge_commit_sha'] == expected and pr['base']['ref'] == 'develop')
    canonical(pr['base']['repo'])
    canonical(pr['head']['repo'])
    owner(pr['merged_by'])
    head = sha(pr['head']['sha'])
    # Deliberately require GitHub's merge-commit method. A squash/rebase/direct
    # push cannot supply this exact ancestry from the authenticated merged PR.
    require([parent['sha'] for parent in commit['parents']] == [event['before'], head])
    require(pr['base']['sha'] == event['before'])
    timestamp(pr['merged_at'])
    return pr, commit


def merged_pr(api, expected, event):
    pr, commit = merged_identity(api, expected, event)
    # Existing separate-session review handoff, never a new human approval.
    # Exactly one record; stale/ambiguous/pending records fail closed.
    review_record(pr.get('body'), pr['head']['sha'])
    return pr, commit


def merge_tree(commit, expected, pr):
    """Only a two-parent merge of the canonical base and head can supply the tree."""
    base, head = sha(pr['base']['sha']), sha(pr['head']['sha'])
    require(len({base, head, sha(expected)}) == 3)
    require(commit.get('sha') == expected)
    parents = commit.get('parents')
    require(isinstance(parents, list) and len(parents) == 2)
    require(all(isinstance(parent, dict) for parent in parents))
    require([parent.get('sha') for parent in parents] == [base, head])
    return sha(commit['commit']['tree']['sha'])


def workflow_merge(api, pr, selected, workflow, called):
    return attempt_merge(api, pr, selected, workflow, called, timestamp(pr['merged_at']))


def attempt_merge(api, pr, selected, workflow, called, before):
    """Look up the selected attempt's local reusable workflow, never the live PR ref."""
    run_id, attempt = selected['id'], selected['run_attempt']
    run = api.get(f'actions/runs/{run_id}/attempts/{attempt}')
    run_identity(run, pr['head']['sha'], workflow, 'pull_request', pr['head']['ref'])
    require(run['id'] == run_id and run['run_attempt'] == attempt)
    require(run['status'] == 'completed' and run['conclusion'] == 'success')
    require(timestamp(run['updated_at']) <= before)
    refs = run.get('referenced_workflows')
    require(isinstance(refs, list) and len(refs) == 1 and isinstance(refs[0], dict))
    candidate = sha(refs[0].get('sha'))
    require(refs[0].get('ref') == f"refs/pull/{pr['number']}/merge")
    require(refs[0].get('path') == f'{REPOSITORY}/{called}@{candidate}')
    return candidate


def compare_candidate(api, pr, merged, quality):
    """Compare Git objects. This cannot authenticate a review or authorize staging."""
    candidate = workflow_merge(api, pr, quality, VALIDATION, VALIDATE_CALL)
    tested = api.get('commits/' + candidate)
    require(merge_tree(tested, candidate, pr) == merge_tree(merged, pr['merge_commit_sha'], pr))
    return candidate


def run_identity(run, expected, path, event, branch):
    require(run['head_sha'] == expected and run['path'] == path)
    require(run['event'] == event and run['head_branch'] == branch)
    canonical(run['repository'])
    canonical(run['head_repository'])
    require(type(run['id']) is int and run['id'] > 0)
    require(type(run['run_attempt']) is int and run['run_attempt'] > 0)


def pr_association(evidence, pr):
    """Require one exact association; this is NOT an immutable execution snapshot."""
    associations = evidence.get('pull_requests')
    require(isinstance(associations, list) and len(associations) == 1)
    associated = associations[0]
    require(isinstance(associated, dict))
    require(associated.get('id') == pr['id'] and associated.get('number') == pr['number'])
    for side in ('head', 'base'):
        actual, expected = associated.get(side), pr[side]
        require(isinstance(actual, dict) and isinstance(actual.get('repo'), dict))
        require(actual.get('sha') == expected['sha'] and actual.get('ref') == expected['ref'])
        require(actual['repo'].get('id') == expected['repo']['id'] == REPOSITORY_ID)


def jobs_succeeded(api, run, expected, names, before=None):
    attempt = run['run_attempt']
    require(type(attempt) is int and attempt > 0)
    path = f"actions/runs/{run['id']}/attempts/{attempt}"
    start = timestamp(run.get('run_started_at'))
    if attempt > 1:
        snapshot = api.get(path)
        require(snapshot['id'] == run['id'] and snapshot['head_sha'] == expected)
        require(snapshot['run_attempt'] == attempt and timestamp(snapshot.get('run_started_at')) == start)
    jobs = api.collection(path + '/jobs', 'jobs')
    accepted = {}
    for name in names:
        matches = [job for job in jobs if job['name'] == name]
        require(len(matches) == 1)
        job = matches[0]
        require(job['run_id'] == run['id'] and job['head_sha'] == expected)
        require(job['status'] == 'completed' and job['conclusion'] == 'success')
        # A partial rerun can copy a prior success with a new job ID AND
        # attempt number. GitHub preserves its original execution interval.
        require(type(job.get('run_attempt')) is int and job['run_attempt'] == attempt)
        started, completed = timestamp(job.get('started_at')), timestamp(job.get('completed_at'))
        require(start <= started <= completed)
        if attempt > 1:
            require(start < started)  # Same-second retry boundaries are ambiguous.
        if run['status'] == 'completed':
            require(completed <= timestamp(run.get('updated_at')))
        if before is not None:
            require(completed <= before)
        accepted[name] = job
    return accepted


def codeql_alerts_succeeded(api, expected, job, before, pr):
    # The native PR alert-result check is separate from the successful SARIF
    # upload job. Develop push analyses do not emit this PR comparison check.
    checks = api.collection(f'commits/{expected}/check-runs?check_name=CodeQL&filter=latest', 'check_runs')
    native = [check for check in checks if check['name'] == 'CodeQL' and
              check['app']['id'] == 57789 and check['app']['slug'] == 'github-advanced-security']
    require(bool(native))
    check = max(native, key=lambda row: row['id'])
    pr_association(check, pr)
    require(check['head_sha'] == expected and check['status'] == 'completed' and check['conclusion'] == 'success')
    require(timestamp(job['started_at']) <= timestamp(check['started_at']) <=
            timestamp(check['completed_at']) <= before)


def successful_run(api, expected, path, event, branch, names, before=None, wait=False, pr=None):
    runs = api.collection(f'actions/workflows/{path.rsplit("/", 1)[1]}/runs?head_sha={expected}&event={event}',
                          'workflow_runs')
    if not runs:
        if wait:
            raise Pending('Waiting for security run')
        raise Blocked('Required workflow absent')
    # Never fall back to an older successful run/attempt after a newer failure.
    run = max(runs, key=lambda row: row['id'])
    run_identity(run, expected, path, event, branch)
    if event == 'pull_request':
        require(isinstance(pr, dict) and before is not None)
        pr_association(run, pr)
    if run['status'] != 'completed':
        if wait:
            raise Pending('Waiting for security completion')
        raise Blocked('Required workflow incomplete')
    require(run['conclusion'] == 'success')
    if before is not None:
        require(timestamp(run['updated_at']) <= before)
    jobs = jobs_succeeded(api, run, expected, names, before)
    if path == SECURITY and event == 'pull_request':
        codeql_alerts_succeeded(api, expected, jobs['CodeQL'], before, pr)
    return run


def _verify_metadata(expected, env, event, api):
    """Validate all available metadata. Returning diagnostics never admits SSH."""
    context(expected, env, event)
    current_branch(api, expected)
    pr, merged = merged_pr(api, expected, event)
    run_id, attempt = int(env['GITHUB_RUN_ID']), int(env['GITHUB_RUN_ATTEMPT'])
    run = api.get(f'actions/runs/{run_id}')
    run_identity(run, expected, DEPLOY, 'push', 'develop')
    require(run['id'] == run_id and run['run_attempt'] == attempt)
    require(run['status'] == 'in_progress')
    owner(run['actor'])
    owner(run['triggering_actor'])
    jobs_succeeded(api, run, expected, QUALITY_JOBS)
    # Independently reject pre-merge CI bypass, including missing PR security.
    merged_at = timestamp(pr['merged_at'])
    head, branch = pr['head']['sha'], pr['head']['ref']
    quality = successful_run(api, head, VALIDATION, 'pull_request', branch, QUALITY_JOBS, merged_at, pr=pr)
    pr_security = successful_run(api, head, SECURITY, 'pull_request', branch,
                                 SECURITY_JOBS | {'candidate / Verify CodeQL candidate'}, merged_at, pr=pr)
    candidate = compare_candidate(api, pr, merged, quality)
    require(candidate == workflow_merge(api, pr, pr_security, SECURITY, SECURITY_CALL))
    security = successful_run(api, expected, SECURITY, 'push', 'develop', SECURITY_JOBS, wait=True)
    current_branch(api, expected)  # Recheck after the evidence reads/poll.
    return {'sourceSha': expected, 'reviewedHead': head, 'pullRequest': pr['number'],
            'validationRun': run_id, 'attempt': attempt, 'securityRun': security['id']}


def verify(expected, env, event, api):
    _verify_metadata(expected, env, event, api)
    # F1: live REST run/check pull_requests entries can follow the PR's CURRENT
    # head and can be absent after merge; they do not attest the tested base.
    # The two reusable-workflow SHAs and processed SARIF diagnostic bind the
    # candidate, but cannot authenticate the native alert decision or review.
    # No switch, matching association, status or timing can replace that proof.
    # Keep automatic admission blocked until a separately reviewed design can
    # bind BOTH pre-merge executions and the native alert comparison immutably.
    raise UnprovenPRBase('Immutable security/native CodeQL PR-base provenance unavailable')


def admit(expected, *, wait_seconds=0):
    env = os.environ
    event = json.loads(Path(env['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
    # Context/activation checks must happen before token use or network access.
    context(expected, env, event)
    # Keep the diagnostic subprocess independent of any caller credentials.
    git_environment = {name: env[name] for name in env if name not in (
        'GH_TOKEN', 'GITHUB_TOKEN', 'VPS_HOST', 'VPS_USER', 'VPS_SSH_KEY',
        'STAGING_KNOWN_HOSTS', 'STAGING_DIAGNOSTIC_HOST', 'STAGING_DIAGNOSTIC_KEY',
        'SSH_AUTH_SOCK', 'SSH_AGENT_PID')}
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], timeout=10,
                                    stderr=subprocess.DEVNULL, env=git_environment).decode().strip() == expected)
    api = GitHub(env.get('GH_TOKEN'))
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            return verify(expected, env, event, api)
        except Pending:
            if time.monotonic() >= deadline:
                raise Blocked('Security evidence not ready') from None
            time.sleep(min(60, max(0, deadline - time.monotonic())))


def main():
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in ('--wait', '--check'))
        evidence = admit(os.environ['GITHUB_SHA'], wait_seconds=2400 if sys.argv[1] == '--wait' else 0)
        print(json.dumps(evidence, sort_keys=True))  # Public identities only.
    except UnprovenPRBase:
        print('BLOCKED: immutable security/native CodeQL PR-base provenance unavailable.', file=sys.stderr)
        return 1
    except Exception:
        print('BLOCKED: automatic staging admission not verified.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
