"""Offline HP-95 canary. All online principals, events and the GH verifier are simulated."""
import copy
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import candidate_receipt as receipt
import staging_admission as gate
from test_staging_admission import BEFORE, CANDIDATE, EARLIER, FakeGitHub, HEAD, SOURCE

POLICY = receipt.Policy('8' * 40, 7501, 7502)
REVIEWED = '2026-11-01T11:24:00Z'
PUBLISHED = '2026-11-01T11:28:00Z'
UPLOAD = '11111111-2222-4333-8444-555555555555'


class CandidateReceiptTests(unittest.TestCase):
    def setUp(self):
        api = self.api = FakeGitHub()
        self.required = api.rows['branches/develop']['protection']['required_status_checks']['checks']
        self.required.append({'context': receipt.CHECK, 'app_id': POLICY.app_id})
        api.pr['user'] = gate.OWNER.copy()
        self.jobs = []
        for run in (20, 30):
            for job in api.rows[f'actions/runs/{run}/attempts/1/jobs']:
                self.jobs.append(job)
                job['id'] = 500 + len(self.jobs)
        self.scan = {'commit_sha': CANDIDATE, 'ref': 'refs/pull/95/merge', 'tool': {'name': 'CodeQL'},
                     'error': '', 'analysis_key': gate.SECURITY + ':codeql', 'id': 119,
                     'category': 'hp77-javascript-typescript', 'sarif_id': UPLOAD}
        api.rows['code-scanning/analyses?ref=refs%2Fpull%2F95%2Fmerge'] = [self.scan]
        api.rows['code-scanning/analyses?sarif_id=' + UPLOAD] = [self.scan]
        api.rows['code-scanning/sarifs/' + UPLOAD] = {'processing_status': 'complete'}
        self.head_checks = [api.native, {'name': 'CodeQL', 'app': {'id': 15368}}]
        api.rows[f'commits/{HEAD}/check-runs?filter=all'] = self.head_checks
        # Construct pre-merge evidence before the real merge commit is known.
        pr = dict(api.pr, state='open', merged=False, merged_at=None, merge_commit_sha=CANDIDATE)
        before = gate.timestamp(PUBLISHED)
        facts, _ = receipt.candidate(api, pr, POLICY, before)
        self.review = {'id': 120, 'state': 'APPROVED', 'submitted_at': REVIEWED,
                       'commit_id': HEAD, 'user': {'id': POLICY.reviewer_id},
                       'body': 'HP95-Candidate: ' + receipt.digest(receipt.encoded(facts))}
        self.reviews = api.rows['pulls/95/reviews'] = [self.review]
        with patch.dict(api.rows, {'pulls/95': pr}), \
                patch.dict(api.rows['branches/develop']['commit'], sha=BEFORE):
            self.subject = receipt.prepare(api, 95, POLICY, before)
        self.check = {'name': receipt.CHECK, 'head_sha': CANDIDATE, 'id': 141,
                      'app': {'id': POLICY.app_id}, 'external_id': receipt.digest(self.subject),
                      'status': 'completed', 'conclusion': 'success', 'started_at': REVIEWED,
                      'completed_at': PUBLISHED}
        self.checks = api.rows[f'commits/{CANDIDATE}/check-runs?filter=all'] = [self.check]

    def replay(self):
        return receipt.replay(self.api, SOURCE, self.api.env, self.api.event, POLICY, 'TEST_TOKEN')

    def test_premerge_and_postmerge_match_even_if_rest_associations_disappear(self):
        for row in (self.api.pr_validation, self.api.pr_security, self.api.native):
            row['pull_requests'] = []
        self.api.pr['body'] = 'Arbitrary PR text'
        def verifier(command, **kw):
            self.assertEqual(command[:3], ['/usr/bin/gh', 'attestation', 'verify'])
            self.assertEqual(Path(command[3]).read_bytes(), self.subject)
            self.assertEqual(Path(command[3]).parent, Path(kw['cwd']))
            self.assertEqual(command[4:], [
                '--hostname', 'github.com', '--repo', gate.REPOSITORY,
                '--signer-workflow', gate.REPOSITORY + '/.github/workflows/hp95-issuer.yml',
                '--signer-digest', POLICY.revision, '--source-ref', 'refs/heads/develop',
                '--source-digest', BEFORE, '--predicate-type', 'https://slsa.dev/provenance/v1',
                '--deny-self-hosted-runners'])
            self.assertTrue(kw['check'])
            self.assertEqual(set(kw['env']), {'HOME', 'GH_TOKEN', 'GH_PROMPT_DISABLED'})
            self.assertEqual(kw['stdout'], subprocess.DEVNULL)
            self.assertEqual(kw['stderr'], subprocess.DEVNULL)
        with patch.object(receipt.subprocess, 'run', side_effect=verifier) as run:
            self.assertEqual(self.replay(), {'diagnosticOnly': True, 'sourceSha': SOURCE,
                                             'receipt': receipt.digest(self.subject)})
            run.assert_called_once()
            self.assertFalse(Path(run.call_args.args[0][3]).exists())

    def test_live_admission_never_consumes_the_rehearsal(self):
        with patch.object(receipt.subprocess, 'run') as command:
            self.assertTrue(self.replay()['diagnosticOnly'])
            with self.assertRaises(gate.UnprovenPRBase):
                gate.verify(SOURCE, self.api.env, self.api.event, self.api)
            command.assert_called_once()

    def test_app_canary_never_satisfies_delivery_even_on_the_right_commit(self):
        # Give the diagnostic every other field of a valid gate, including
        # the pinned App, expected tree and receipt. Its name must disqualify it.
        with patch.object(receipt.subprocess, 'run') as verify:
            for result in ('neutral', 'success'):
                with patch.dict(self.check, name='hp95/app-canary', conclusion=result):
                    with self.assertRaises(gate.Blocked):
                        self.replay()
            verify.assert_not_called()

    def test_prepare_rejects_stale_or_unmerged_candidate_identity(self):
        pr = dict(self.api.pr, state='open', merged=False, merged_at=None, merge_commit_sha=CANDIDATE)
        for field, value in (('state', 'closed'), ('merged', True), ('draft', True),
                             ('merge_commit_sha', HEAD), ('number', 48)):
            with self.subTest(field=field), patch.dict(self.api.rows, {'pulls/95': {**pr, field: value}}), \
                    patch.dict(self.api.rows['branches/develop']['commit'], sha=BEFORE):
                with self.assertRaises(gate.Blocked):
                    receipt.prepare(self.api, 95, POLICY, gate.timestamp(PUBLISHED))
        with patch.dict(self.api.rows, {'pulls/95': pr}), self.assertRaises(gate.Blocked):
            receipt.prepare(self.api, 95, POLICY, gate.timestamp(PUBLISHED))

    def test_records_are_bound_to_operator_pins_and_independent_review(self):
        for policy in (('0'*40, 123, 123), ('a'*40, gate.OWNER['id'], 500),
                       ('a'*40, True, 500), ('a'*40, 123, 15368), ('a'*40, 123, 57789)):
            with self.subTest(policy=policy), self.assertRaises(gate.Blocked):
                receipt.Policy(*policy)
        with patch.object(receipt.subprocess, 'run') as run:
            for alternative in (receipt.Policy('1'*40, 7501, 7502),
                                receipt.Policy('8'*40, 7500, 7502),
                                receipt.Policy('8'*40, 7501, 7503)):
                with self.subTest(pin=alternative), self.assertRaises(gate.Blocked):
                    receipt.replay(self.api, SOURCE, self.api.env, self.api.event, alternative, 'TEST')
            run.assert_not_called()

    def test_mismatch_rejected_before_verifier_or_access_to_deployment(self):
        api = self.api
        mutations = [
            (api.env, gate.SWITCH, ''), (api.env, 'HP93_APPROVED_HEAD', SOURCE),
            (api.env, 'GITHUB_REF_PROTECTED', 'false'), (api.env, 'GITHUB_REF', 'refs/heads/master'),
            (api.event, 'forced', True), (api.event, 'before', '2'*40),
            (api.rows['commits/' + SOURCE], 'parents', [{'sha': BEFORE}]),
            (api.rows['commits/' + SOURCE]['commit']['tree'], 'sha', '0'*39 + '1'),
            (api.rows['commits/' + CANDIDATE], 'parents', [{'sha': '1'*40}, {'sha': HEAD}]),
            (api.rows['commits/' + CANDIDATE]['commit']['tree'], 'sha', '7'*40),
            (self.required[-1], 'app_id', 999), (self.check['app'], 'id', 15368),
            (self.check, 'head_sha', HEAD), (self.check, 'external_id', 'sha256:' + '0'*64),
            (self.check, 'completed_at', EARLIER), (self.check, 'completed_at', '2026-11-02T00:00:00Z'),
            (self.scan, 'id', 101), (self.scan, 'commit_sha', HEAD),
            (self.scan, 'ref', 'refs/pull/94/merge'), (self.scan, 'error', 'processing'),
            (api.native['app'], 'id', 999), (api.native, 'id', 123), (api.native, 'head_sha', BEFORE),
            (self.review['user'], 'id', gate.OWNER['id']), (self.review, 'state', 'DISMISSED'),
            (self.review, 'body', api.pr['body']), (self.review, 'submitted_at', '2026-11-01T10:00:00Z'),
            (self.review, 'commit_id', BEFORE), (self.review, 'id', 222),
            (api.pr['user'], 'id', POLICY.reviewer_id),
            (api.pr_security, 'run_attempt', 2), (api.pr_validation, 'run_attempt', 2),
            (self.jobs[0], 'run_attempt', 2), (self.jobs[1], 'id', 999)]
        for row in [api.native, self.check, *self.jobs]:
            mutations.extend((row, 'conclusion', verdict) for verdict in
                             ('skipped', 'failure', 'neutral', 'cancelled', None))
            mutations.append((row, 'status', 'in_progress'))
        with patch.object(receipt.subprocess, 'run') as run:
            for i, (row, field, value) in enumerate(mutations):
                with self.subTest(index=i, key=field), patch.dict(row, {field: value}):
                    with self.assertRaises(gate.Blocked):
                        self.replay()
            run.assert_not_called()

    def test_missing_and_duplicate_evidence_fail_closed(self):
        for rows in (self.reviews, self.checks, self.head_checks,
                     self.api.rows['code-scanning/analyses?sarif_id=' + UPLOAD]):
            for copies in (0, 2):
                previous = rows[:]
                try:
                    rows[:] = previous * copies
                    with self.subTest(copies=copies), self.assertRaises(gate.Blocked):
                        self.replay()
                finally:
                    rows[:] = previous

    def test_no_fallback_to_unverified_bytes_or_an_older_success(self):
        for failure in (FileNotFoundError(), subprocess.TimeoutExpired(['gh'], 45),
                        subprocess.CalledProcessError(1, ['gh'], stderr='PRIVATE_MESSAGE')):
            with self.subTest(failure=type(failure)), patch.object(receipt.subprocess, 'run', side_effect=failure):
                with self.assertRaisesRegex(gate.Blocked, '^Candidate attestation not verified$'):
                    self.replay()
        with patch.object(receipt.subprocess, 'run') as run:
            rows = self.api.rows[f'actions/workflows/security-audit.yml/runs?head_sha={HEAD}&event=pull_request']
            rows.append(dict(copy.deepcopy(rows[0]), id=999, conclusion='failure'))
            with self.assertRaises(gate.Blocked):
                self.replay()
            run.assert_not_called()

    def test_revocation_or_change_during_verification_is_observed(self):
        for row, key, value in ((self.review, 'state', 'DISMISSED'), (self.check, 'id', 1111),
                                (self.api.pr_security, 'run_attempt', 2),
                                (self.api.rows['branches/develop']['commit'], 'sha', BEFORE)):
            def changed(*args, **kwargs):
                row[key] = value
            with self.subTest(key=key), patch.dict(row, {}), \
                    patch.object(receipt.subprocess, 'run', side_effect=changed) as run:
                with self.assertRaises(gate.Blocked):
                    self.replay()
                run.assert_called_once()
