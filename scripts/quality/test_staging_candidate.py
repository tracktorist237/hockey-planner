"""PR metadata replay. No network, runtime credentials or writes to the repository."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pr_candidate as candidate
from staging_admission import Blocked, REPOSITORY, SECURITY


class CandidateTests(unittest.TestCase):
    def setUp(self):
        # The PR and Git objects are recorded. The prospective SARIF row is synthetic.
        fixture = Path(__file__).parent / 'fixtures/github/hp95-pr30-merge.json'
        data = json.loads(fixture.read_text(encoding='utf-8'))
        pr, self.tested = data['pr'], data['tested']
        self.event = {'repository': pr['base']['repo'].copy(), 'number': 30, 'pull_request': pr}
        ref = 'refs/pull/30/merge'
        upload = '11111111-2222-4333-8444-555555555555'
        self.env = {'GITHUB_REPOSITORY': REPOSITORY, 'GITHUB_EVENT_NAME': 'pull_request',
                    'GITHUB_WORKFLOW_REF': f'{REPOSITORY}/{SECURITY}@{ref}',
                    'GITHUB_WORKFLOW_SHA': self.tested['sha'], 'GITHUB_SHA': self.tested['sha'],
                    'GITHUB_REF': ref, 'GITHUB_BASE_REF': 'develop', 'GITHUB_RUN_ID': '111',
                    'GITHUB_RUN_ATTEMPT': '2', 'SARIF_ID': upload}
        self.status = {'processing_status': 'complete', 'analyses_url': 'https://example.invalid/untrusted'}
        self.row = {'sarif_id': upload, 'id': 87, 'tool': {'name': 'CodeQL'}, 'error': '',
                    'category': 'hp77-javascript-typescript', 'analysis_key': SECURITY + ':codeql',
                    'commit_sha': self.tested['sha'], 'ref': ref}
        self.rows = [self.row]
        self.paths = []

    def get(self, path):
        self.paths.append(path)
        if path == 'commits/' + self.tested['sha']:
            return self.tested
        self.assertEqual(path, 'code-scanning/sarifs/' + self.env['SARIF_ID'])
        return self.status

    def collection(self, path):
        self.paths.append(path)
        self.assertEqual(path, 'code-scanning/analyses?sarif_id=' + self.env['SARIF_ID'])
        return self.rows

    def test_exact_merge_and_single_processed_analysis(self):
        result = candidate.observe(self.env, self.event, self)
        self.assertIs(result['diagnosticOnly'], True)
        self.assertEqual((result['run'], result['attempt'], result['analysis']), (111, 2, 87))
        self.assertEqual(result['tree'], self.tested['commit']['tree']['sha'])
        self.assertEqual([result['base'], result['head']], [p['sha'] for p in self.tested['parents']])
        self.assertEqual(result['merge'], self.tested['sha'])
        self.assertEqual(len(self.paths), 3)
        self.assertNotIn('example.invalid', str(self.paths))

    def test_wrong_upload_or_analysis_cannot_replace_the_actual_result(self):
        for key, value in (('sarif_id', 'other'), ('ref', 'refs/pull/29/merge'),
                           ('commit_sha', self.event['pull_request']['head']['sha']),
                           ('category', 'other'), ('analysis_key', 'other:codeql'),
                           ('tool', {'name': 'Another tool'}), ('error', 'failed'),
                           ('id', 0), ('id', True)):
            self.rows = [{**self.row, key: value}]
            with self.subTest(field=key), self.assertRaises(Blocked):
                candidate.observe(self.env, self.event, self)
        for self.rows in ([], [self.row, self.row]):
            with self.assertRaises(Blocked):
                candidate.observe(self.env, self.event, self)

    def test_pending_or_failed_processing_never_reads_analyses(self):
        for self.status in ({}, {'processing_status': 'pending'}, {'processing_status': 'failed'},
                            {'processing_status': 'complete', 'errors': ['failure']}):
            with self.assertRaises(Blocked):
                candidate.observe(self.env, self.event, self)
        self.assertFalse(any('analyses?' in p for p in self.paths))

    def test_reject_alternate_trigger_fork_and_malformed_input(self):
        for key, value in (('GITHUB_EVENT_NAME', 'pull_request_target'), ('GITHUB_EVENT_NAME', 'push'),
                           ('GITHUB_REF', 'refs/heads/develop'), ('GITHUB_BASE_REF', 'master'),
                           ('GITHUB_WORKFLOW_REF', 'other'), ('GITHUB_WORKFLOW_SHA', '0' * 40),
                           ('SARIF_ID', ''), ('SARIF_ID', '../untrusted')):
            with self.subTest(field=key), self.assertRaises(Blocked):
                candidate.observe({**self.env, key: value}, self.event, self)
        self.assertFalse(any(p.startswith('code-scanning/') for p in self.paths))
        self.event['pull_request']['head']['repo']['id'] = 1
        with self.assertRaises(Blocked):
            candidate.observe(self.env, self.event, self)

    def test_failures_never_print_event_token_or_response_text(self):
        with tempfile.TemporaryDirectory() as folder:
            event = Path(folder) / 'event'
            event.write_text(json.dumps({**self.event, 'body': 'PRIVATE_BODY'}), encoding='utf-8')
            env = {**self.env, 'GITHUB_EVENT_PATH': str(event), 'GH_TOKEN': 'PRIVATE_TOKEN'}
            with patch.dict(candidate.os.environ, env, clear=True), \
                    patch.object(candidate.GitHub, 'get', side_effect=ValueError('PRIVATE_RESPONSE')), \
                    patch('builtins.print') as output:
                self.assertEqual(candidate.main(), 1)
                self.assertNotIn('PRIVATE_', str(output.call_args_list))


if __name__ == '__main__':
    unittest.main()
