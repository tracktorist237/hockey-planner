"""HP-95 PR diagnostic. No write permission, attestation, review or staging access."""
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError

from staging_admission import GitHub, REPOSITORY, SECURITY, canonical, merge_tree, require, sha


def positive(value):
    require(type(value) is int and value > 0)
    return value


def check_analysis(api, upload, candidate, ref):
    # The upload ID comes from the analyze step in this security run. Rebuild
    # both paths locally. Never follow URLs supplied in upload or analysis data.
    require(isinstance(upload, str) and re.fullmatch(
        r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', upload))
    status = api.get('code-scanning/sarifs/' + upload)
    require(status.get('processing_status') == 'complete' and not status.get('errors'))
    rows = api.collection('code-scanning/analyses?sarif_id=' + upload)
    require(len(rows) == 1)
    row = rows[0]
    require(row['sarif_id'] == upload and row['commit_sha'] == candidate and row['ref'] == ref)
    require(row['tool']['name'] == 'CodeQL' and row['error'] == '')
    require(row['analysis_key'] == SECURITY + ':codeql')
    require(row['category'] == 'hp77-javascript-typescript')
    return positive(row['id'])


def observe(env, event, api):
    require(env['GITHUB_EVENT_NAME'] == 'pull_request' and env['GITHUB_REPOSITORY'] == REPOSITORY)
    pr = event['pull_request']
    for repository in (event['repository'], pr['base']['repo'], pr['head']['repo']):
        canonical(repository)
    number = positive(pr['number'])
    require(positive(event['number']) == number and pr['base']['ref'] == 'develop')
    ref = f'refs/pull/{number}/merge'
    require(env['GITHUB_REF'] == ref and env['GITHUB_BASE_REF'] == 'develop')
    candidate = sha(env['GITHUB_SHA'])
    require(env['GITHUB_WORKFLOW_REF'] == f'{REPOSITORY}/{SECURITY}@{ref}')
    require(env['GITHUB_WORKFLOW_SHA'] == candidate)
    tree = merge_tree(api.get('commits/' + candidate), candidate, pr)
    analysis = check_analysis(api, env['SARIF_ID'], candidate, ref)
    # A PR can edit this code. These identifiers help reproduce the check.
    # No release consumer may use this output as an admission record.
    return {'diagnosticOnly': True, 'repositoryId': event['repository']['id'],
            'prId': positive(pr['id']), 'number': number, 'base': pr['base']['sha'],
            'head': pr['head']['sha'], 'merge': candidate, 'tree': tree,
            'run': positive(int(env['GITHUB_RUN_ID'])), 'attempt': positive(int(env['GITHUB_RUN_ATTEMPT'])),
            'upload': env['SARIF_ID'], 'analysis': analysis}


def main():
    try:
        event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
        result = observe(os.environ, event, GitHub(os.environ['GH_TOKEN']))
        print(json.dumps(result, sort_keys=True))
        return 0
    except HTTPError as exc:
        print(f'CodeQL candidate metadata unavailable (HTTP {exc.code}).', file=sys.stderr)
    except Exception as exc:
        # Emit a code location only. Neither exception text nor response bodies are safe.
        tb = exc.__traceback__
        line = 0
        while tb:
            if tb.tb_frame.f_code.co_filename == __file__:
                line = tb.tb_lineno
            tb = tb.tb_next
        print(f'CodeQL candidate verification blocked at line {line}.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
