"""HP-95 candidate reconstruction and offline attestation experiment.

The staging reader uses the CI facts only. This module cannot establish
GitHub's native comparison policy or authorize a deployment on its own.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import staging_admission as gate
from pr_candidate import check_analysis, positive
from staging_admission import REPOSITORY, require, sha, timestamp

CHECK = 'delivery/admission'
SIGNER = REPOSITORY + '/.github/workflows/hp95-issuer.yml'


@dataclass(frozen=True)
class Policy:
    """All three pins must come from the operator, never from PR or receipt data."""
    revision: str
    reviewer_id: int
    app_id: int

    def __post_init__(self):
        sha(self.revision)
        require(positive(self.reviewer_id) != gate.OWNER['id'])
        require(positive(self.app_id) not in (15368, 57789))


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


def digest(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def one(rows):
    require(len(rows) == 1)
    return rows[0]


def execution(api, pr, path, called, names, before):
    """First attempt only. Never reuse green jobs from a prior attempt."""
    head = pr['head']['sha']
    query = f"actions/workflows/{path.rsplit('/', 1)[1]}/runs?head_sha={head}&event=pull_request"
    run = one(api.collection(query, 'workflow_runs'))
    gate.run_identity(run, head, path, 'pull_request', pr['head']['ref'])
    require(run['run_attempt'] == 1 and run['status'] == 'completed' and run['conclusion'] == 'success')
    require(timestamp(run['updated_at']) <= before)
    jobs = gate.jobs_succeeded(api, run, head, names, before)
    candidate = gate.attempt_merge(api, pr, run, path, called, before)
    return candidate, {'run': run['id'], 'attempt': 1,
                       'jobs': {name: positive(job['id']) for name, job in jobs.items()}}, jobs


def check_run(api, commit, name, app_id, before):
    rows = api.collection(f'commits/{commit}/check-runs?filter=all', 'check_runs')
    check = one([row for row in rows if row['name'] == name])
    require(check['head_sha'] == commit and positive(check['app']['id']) == app_id)
    require(check['status'] == 'completed' and check['conclusion'] == 'success')
    require(timestamp(check['started_at']) <= timestamp(check['completed_at']) <= before)
    positive(check['id'])
    return check


def protected_tip(api, expected, policy):
    required = gate.current_branch(api, expected)
    require(one([row for row in required if row['context'] == CHECK])['app_id'] == policy.app_id)


def candidate(api, pr, policy, before):
    data, finished = ci_facts(api, pr, before)
    data.update(policy=policy.revision, gateApp=policy.app_id, reviewer=policy.reviewer_id)
    return data, finished


def ci_facts(api, pr, before):
    """Reconstruct B/H/M/T using the exact test merge from both workflow attempts."""
    number = positive(pr['number'])
    for side in ('base', 'head'):
        gate.canonical(pr[side]['repo'])
        sha(pr[side]['sha'])
    require(pr['base']['ref'] == 'develop' and pr['draft'] is False)
    head = pr['head']['sha']
    merge, quality, quality_jobs = execution(
        api, pr, gate.VALIDATION, gate.VALIDATE_CALL, gate.QUALITY_JOBS, before)
    other, security, security_jobs = execution(
        api, pr, gate.SECURITY, gate.SECURITY_CALL,
        gate.SECURITY_JOBS | {'candidate / Verify CodeQL candidate'}, before)
    require(merge == other and quality['run'] != security['run'])
    tree = gate.merge_tree(api.get('commits/' + merge), merge, pr)
    # This proves upload identity and processing, NOT the native comparison base.
    ref = f'refs/pull/{number}/merge'
    rows = api.collection(f'code-scanning/analyses?ref=refs%2Fpull%2F{number}%2Fmerge')
    scan = one([r for r in rows if r['commit_sha'] == merge and
                r['analysis_key'] == gate.SECURITY + ':codeql' and r['category'] == 'hp77-javascript-typescript'])
    upload = scan['sarif_id']
    analysis = check_analysis(api, upload, merge, ref)
    require(analysis == positive(scan['id']))
    checks = api.collection(f'commits/{head}/check-runs?filter=all', 'check_runs')
    native = one([r for r in checks if r['name'] == 'CodeQL' and r['app']['id'] == 57789])
    require(native['app']['slug'] == 'github-advanced-security' and native['head_sha'] == head)
    require(native['status'] == 'completed' and native['conclusion'] == 'success')
    positive(native['id'])
    require(timestamp(security_jobs['CodeQL']['started_at']) <= timestamp(native['started_at'])
            <= timestamp(native['completed_at']) <= before)
    finished = max(timestamp(job['completed_at']) for job in
                   [*quality_jobs.values(), *security_jobs.values(), native])
    return {'version': 1, 'repositoryId': gate.REPOSITORY_ID, 'prId': positive(pr['id']),
            'number': number, 'base': pr['base']['sha'], 'head': head,
            'merge': merge, 'tree': tree, 'quality': quality, 'security': security,
            'codeql': {'upload': upload, 'analysis': analysis, 'check': positive(native['id'])}}, finished


def record(api, pr, policy, before):
    data, finished = candidate(api, pr, policy, before)
    # The marker binds an authenticated, still-active review to this candidate.
    # PR text, issue comments and a copied marker from any other user are ignored.
    require(positive(pr['user']['id']) != policy.reviewer_id)
    reviews = api.collection(f"pulls/{data['number']}/reviews")
    review = one([r for r in reviews if r['user']['id'] == policy.reviewer_id
                  and r['commit_id'] == data['head']])
    require(review['state'] == 'APPROVED' and positive(review['user']['id']) == policy.reviewer_id)
    require(review['body'].splitlines()[:1] == ['HP95-Candidate: ' + digest(encoded(data))])
    submitted = timestamp(review['submitted_at'])
    require(finished <= submitted <= before)
    data['reviewId'] = positive(review['id'])
    data['submittedAt'] = review['submitted_at']
    return encoded(data), data


def prepare(api, number, policy, before):
    """Rehearse the publisher side on a ready, current, same-repo PR. No signing."""
    path = f'pulls/{positive(number)}'
    pr = api.get(path)
    require(pr['number'] == number and pr['state'] == 'open' and pr['merged'] is False)
    base = sha(pr['base']['sha'])
    protected_tip(api, base, policy)
    payload, facts = record(api, pr, policy, before)
    require(pr['merge_commit_sha'] == facts['merge'])
    fresh = api.get(path)
    require(fresh['id'] == facts['prId'] and fresh['number'] == number and fresh['state'] == 'open')
    require(fresh['draft'] is False and fresh['merged'] is False)
    require(fresh['base']['ref'] == 'develop' and fresh['base']['sha'] == base)
    require(fresh['head']['sha'] == facts['head'] and fresh['merge_commit_sha'] == facts['merge'])
    protected_tip(api, base, policy)
    return payload


def verify_attestation(payload, policy, base, read_token):
    """Use GitHub CLI in a clean directory, with no inherited host/config overrides."""
    require(bool(read_token))
    with tempfile.TemporaryDirectory(prefix='hp95-check-') as directory:
        path = Path(directory) / 'admission.json'
        path.write_bytes(payload)
        command = ['/usr/bin/gh', 'attestation', 'verify', str(path),
                   '--hostname', 'github.com', '--repo', REPOSITORY,
                   '--signer-workflow', SIGNER, '--signer-digest', sha(policy.revision),
                   '--source-ref', 'refs/heads/develop', '--source-digest', sha(base),
                   '--predicate-type', 'https://slsa.dev/provenance/v1', '--deny-self-hosted-runners']
        try:
            subprocess.run(command, cwd=directory, timeout=45, check=True,
                           env={'HOME': directory, 'GH_TOKEN': read_token, 'GH_PROMPT_DISABLED': '1'},
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            raise gate.Blocked('Candidate attestation not verified') from None


def replay(api, expected, env, event, policy, read_token):
    """Diagnostic only. This never supplies authorization to the SSH transport."""
    def snapshot():
        gate.context(expected, env, event)
        require(not env.get('HP93_APPROVED_HEAD'))
        protected_tip(api, expected, policy)
        pr, published = gate.merged_identity(api, expected, event)
        cutoff = timestamp(pr['merged_at'])
        payload, facts = record(api, pr, policy, cutoff)
        require(gate.merge_tree(published, expected, pr) == facts['tree'])
        check = check_run(api, facts['merge'], CHECK, policy.app_id, cutoff)
        require(check['external_id'] == digest(payload))
        require(timestamp(facts['submittedAt']) <= timestamp(check['completed_at']))
        return payload, check['id'], facts['base']

    original = snapshot()
    verify_attestation(original[0], policy, original[2], read_token)
    require(snapshot() == original)
    protected_tip(api, expected, policy)
    return {'diagnosticOnly': True, 'receipt': digest(original[0]), 'sourceSha': expected}
