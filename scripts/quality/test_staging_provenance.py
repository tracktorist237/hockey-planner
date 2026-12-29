"""F1: real public REST projections plus mutations, with no network or SSH.

Successful metadata comparisons are not post-merge admission evidence. The
production verifier must still block the unproven immutable comparison base.
"""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import staging_admission as admission

FIXTURE = Path(__file__).parent / 'fixtures/github/hp95-pr-provenance.json'


class RecordedGitHub:
    def __init__(self):
        self.data = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.pr = self.data['pr']
        self.runs = self.data['runs']
        self.rows = {}
        for name in ('quality', 'security'):
            run = self.runs[name]
            workflow = run['path'].rsplit('/', 1)[1]
            head = run['head_sha']
            self.rows[f'actions/workflows/{workflow}/runs?head_sha={head}&event=pull_request'] = [run]
            self.rows[f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs"] = self.data['jobs'][name]
        self.rows[f"commits/{self.pr['head']['sha']}/check-runs?check_name=CodeQL&filter=latest"] = [self.data['native']]

    def collection(self, path, key=None):
        return self.rows[path]

    def check(self, name):
        run = self.runs[name]
        names = admission.QUALITY_JOBS if name == 'quality' else admission.SECURITY_JOBS
        return admission.successful_run(self, self.pr['head']['sha'], run['path'], 'pull_request',
                                        self.pr['head']['ref'], names,
                                        admission.timestamp(self.data['captured_at']), pr=self.pr)['id']


class ProvenanceTests(unittest.TestCase):
    def test_real_pr30_has_equal_trees_and_empty_post_merge_associations(self):
        data = json.loads(FIXTURE.with_name('hp95-pr30-merge.json').read_text(encoding='utf-8'))
        pr, tested, merged = data['pr'], data['tested'], data['merged']
        self.assertNotEqual(tested['sha'], merged['sha'])
        api = RecordedGitHub()
        rows = {'actions/runs/52142041081/attempts/1': data['quality'],
                'actions/runs/52142041093/attempts/1': data['security'], 'commits/' + tested['sha']: tested}
        api.get = rows.__getitem__
        self.assertEqual(admission.compare_candidate(api, pr, merged, data['quality']), tested['sha'])
        with self.assertRaises(admission.Blocked):
            admission.workflow_merge(api, pr, data['security'], admission.SECURITY, admission.SECURITY_CALL)
        for name in ('quality', 'security', 'native'):
            self.assertEqual(data[name]['pull_requests'], [])
            with self.subTest(source=name), self.assertRaises(admission.Blocked):
                admission.pr_association(data[name], pr)
        tested['parents'][0]['sha'] = '1' * 40
        with self.assertRaises(admission.Blocked):
            admission.compare_candidate(api, pr, merged, data['quality'])

    def test_recorded_exact_pr_head_base_and_native_metadata_match(self):
        api = RecordedGitHub()
        self.assertEqual(api.check('quality'), 45903910710)
        self.assertEqual(api.check('security'), 45903910628)

    def test_each_association_field_and_missing_or_ambiguous_evidence_fails_closed(self):
        mutations = [
            lambda record: record.pop('pull_requests'),
            lambda record: record.update(pull_requests=None),
            lambda record: record.update(pull_requests=[]),
            lambda record: record.update(pull_requests={}),
            lambda record: record.update(pull_requests=[None]),
            lambda record: record['pull_requests'].append(copy.deepcopy(record['pull_requests'][0])),
            lambda record: record['pull_requests'][0].update(id=5517831817),
            lambda record: record['pull_requests'][0].update(number=27),
        ]
        for side in ('head', 'base'):
            for field, value in (('sha', 'e' * 40), ('ref', 'another-branch')):
                mutations.append(lambda record, side=side, field=field, value=value:
                                 record['pull_requests'][0][side].update({field: value}))
                mutations.append(lambda record, side=side, field=field:
                                 record['pull_requests'][0][side].pop(field))
            mutations.extend([
                lambda record, side=side: record['pull_requests'][0][side]['repo'].update(id=1),
                lambda record, side=side: record['pull_requests'][0][side]['repo'].pop('id'),
                lambda record, side=side: record['pull_requests'][0][side].update(repo=None),
                lambda record, side=side: record['pull_requests'][0].update({side: None}),
            ])
        for name in ('quality', 'security', 'native'):
            for index, mutate in enumerate(mutations):
                api = RecordedGitHub()
                record = api.data['native'] if name == 'native' else api.runs[name]
                mutate(record)
                with self.subTest(evidence=name, mutation=index), self.assertRaises(admission.Blocked):
                    api.check('security' if name == 'native' else name)

    def test_latest_wrong_pr_or_base_never_falls_back_to_older_matching_success(self):
        for name in ('quality', 'security', 'native'):
            for field in ('number', 'base'):
                api = RecordedGitHub()
                original = api.data['native'] if name == 'native' else api.runs[name]
                newer = copy.deepcopy(original)
                newer['id'] += 1000
                if field == 'number':
                    newer['pull_requests'][0]['number'] = 27
                else:
                    newer['pull_requests'][0]['base']['sha'] = 'e' * 40
                collection = next(rows for rows in api.rows.values() if any(row is original for row in rows))
                collection.append(newer)
                with self.subTest(evidence=name, field=field), self.assertRaises(admission.Blocked):
                    api.check('security' if name == 'native' else name)

    def test_actual_rest_association_is_mutable_and_not_execution_head_snapshot(self):
        api = RecordedGitHub()
        old = api.runs['old_quality_mutable_association']
        self.assertEqual(old['head_sha'], 'f088d3eca29a58fe134091bc5f24a567a2801e7e')
        self.assertNotEqual(old['head_sha'], old['pull_requests'][0]['head']['sha'])
        # This deliberately matches the CURRENT PR despite belonging to an old
        # execution. Matching associations alone must never authorize delivery.
        admission.pr_association(old, api.pr)
        self.assertTrue(api.runs['quality']['referenced_workflows'])
        self.assertEqual(api.runs['security']['referenced_workflows'], [])

    def test_actual_merged_pr_run_has_no_usable_association(self):
        api = RecordedGitHub()
        merged = api.runs['merged_pr_missing_association']
        self.assertEqual(merged['pull_requests'], [])
        with self.assertRaises(admission.Blocked):
            admission.pr_association(merged, api.pr)

    def test_pr_workflow_cannot_omit_canonical_expected_pr(self):
        api = RecordedGitHub()
        run = api.runs['quality']
        with self.assertRaises(admission.Blocked):
            admission.successful_run(api, run['head_sha'], run['path'], 'pull_request',
                                     run['head_branch'], admission.QUALITY_JOBS,
                                     admission.timestamp(api.data['captured_at']))

    def test_unproven_base_cli_is_a_sanitized_failure_not_an_approval(self):
        with patch.object(admission.sys, 'argv', ['admission', '--check']), \
                patch.dict(admission.os.environ, {'GITHUB_SHA': 'a' * 40}), \
                patch.object(admission, 'admit', side_effect=admission.UnprovenPRBase('SECRET_HTTP_BODY')), \
                patch('builtins.print') as output:
            self.assertEqual(admission.main(), 1)
            self.assertIn('BLOCKED: immutable security/native CodeQL PR-base provenance unavailable.',
                          str(output.call_args_list))
            self.assertNotIn('SECRET_HTTP_BODY', str(output.call_args_list))


if __name__ == '__main__':
    unittest.main()
