"""Run the actual decision and transport boundary on isolated GitHub responses."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import deploy_frontend_ssh as transport
import native_admission as native
import staging_admission as gate
import test_candidate_receipt as fixture
from test_staging_admission import BEFORE, CANDIDATE, EARLIER, HEAD, NOW, SOURCE, TREE
from test_security_audit import evaluate_condition
from test_workflows import load


class NativeTests(unittest.TestCase):
    def setUp(self):
        # Reuse the same GitHub objects as the older attestation experiment.
        sample = fixture.CandidateReceiptTests()
        sample.setUp()
        self.api = api = sample.api
        self.review = sample.review
        self.review['user']['type'] = 'Bot'
        self.review['body'] = 'No manually entered marker'
        api.pr['body'] = 'Independent-Review: arbitrary text'
        sample.required.pop()  # No fabricated delivery/admission check.
        self.settings = settings = api.env
        settings.update(HP95_POLICY_SHA=fixture.POLICY.revision,
                        HP95_RULESET_ID='42', HP95_STAGING_AUTODEPLOY=native.LIVE,
                        GITHUB_RUN_ATTEMPT='1', GITHUB_ACTOR_ID='74918383',
                        GITHUB_REF_PROTECTED='true', EXPECTED_SHA=SOURCE)
        rows = api.rows
        self.commit = rows['commits/' + SOURCE]['commit']
        self.report = dict(id=678, user=gate.OWNER.copy(), author_association='OWNER',
                           created_at=fixture.REVIEWED, updated_at=fixture.REVIEWED,
                           issue_url=f'https://api.github.com/repos/{gate.REPOSITORY}/issues/95',
                           performed_via_github_app={'id': 1144995, 'slug': 'chatgpt-codex-connector',
                                                     'owner': {'id': 14957082, 'login': 'openai'}},
                           body=(f'HP95/v1 #95 {HEAD} APPROVE\nBase {BEFORE} Candidate {CANDIDATE}\n'
                                 'Author coordinator Reviewer read_only_agent\n\nChecked the full diff.'))
        rows['issues/95/comments'] = [self.report]
        self.bind()
        jobs = rows['actions/runs/10/attempts/1/jobs']
        jobs[0]['id'] = 401
        self.approved = dict(jobs[0], id=402, name='admission')
        jobs.append(self.approved)
        rows['commits/' + HEAD] = {'sha': HEAD, 'commit': {'tree': {'sha': TREE}}}
        self.comparison = rows[f'compare/{BEFORE}...{HEAD}?per_page=1'] = {
            'status': 'ahead', 'merge_base_commit': {'sha': BEFORE}}
        self.workflow = rows['actions/workflows/deploy-staging-vps.yml'] = {'state': 'active'}
        for sha in (fixture.POLICY.revision, BEFORE, SOURCE):
            rows['git/trees/' + sha] = {'truncated': False, 'tree': [
                {'path': path, 'mode': '040000', 'type': 'tree', 'sha': '1' * 40}
                for path in ('.github', '.security', 'scripts', 'e2e', 'e2e-staging', 'src', 'public')] + [
                {'path': path, 'mode': '100644', 'type': 'blob', 'sha': '2' * 40}
                for path in ('package.json', 'package-lock.json', 'playwright.config.ts',
                             'playwright.staging.config.ts', 'global.json', 'tsconfig.json')]}
        self.pr_rule = {'required_approving_review_count': 1, 'dismiss_stale_reviews_on_push': True,
                        'required_review_thread_resolution': True}
        self.ci_rule = {'strict_required_status_checks_policy': True, 'required_status_checks': [
            {'context': name, 'integration_id': 15368} for name in sorted(native.CHECKS)]}
        self.codeql = {'tool': 'CodeQL', 'alerts_threshold': 'all', 'security_alerts_threshold': 'all'}
        self.rules = rows['rulesets/42'] = {
            'id': 42, 'target': 'branch', 'enforcement': 'active', 'source_type': 'Repository',
            'source': gate.REPOSITORY, 'updated_at': EARLIER,
            'conditions': {'ref_name': {'include': [native.REF], 'exclude': []}},
            'rules': [{'type': 'pull_request', 'parameters': self.pr_rule},
                      {'type': 'required_status_checks', 'parameters': self.ci_rule},
                      {'type': 'code_scanning', 'parameters': {'code_scanning_tools': [self.codeql]}}]}
        self.suite = {'id': 2001, 'actor_id': gate.OWNER['id'], 'repository_id': gate.REPOSITORY_ID,
                      'before_sha': BEFORE, 'after_sha': SOURCE, 'result': 'pass', 'ref': native.REF}
        self.detail = dict(self.suite, rule_evaluations=[
            {'rule_source': {'type': 'ruleset', 'id': 42}, 'enforcement': 'active',
             'rule_type': name, 'result': 'pass'} for name in sorted(native.REQUIRED)])
        self.audit = fixture.FakeGitHub()
        self.audit.rows = {'rulesets/rule-suites?ref=refs%2Fheads%2Fdevelop&time_period=day': [self.suite],
                           'rulesets/rule-suites/2001': self.detail}

    def bind(self):
        title = 'HP-95 test ' + native.title_suffix(self.report)
        self.api.pr['title'] = title
        self.commit['message'] = 'Merge pull request #95 from tracktorist237/quality/hp-95\n\n' + title

    def issue(self):
        return native.snapshot(self.api, SOURCE, self.settings, self.api.event, audit=self.audit)

    def rejected(self, changes):
        for row, key, value in changes:
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}):
                with self.assertRaises((gate.Blocked, KeyError)):
                    self.issue()

    def test_signed_merge_and_unchanged_review_match_after_pr_associations_disappear(self):
        for obj in (self.api.native, self.api.pr_validation, self.api.pr_security):
            obj['pull_requests'] = []
        ticket = self.issue()
        self.assertRegex(ticket, '^sha256:[a-f0-9]{64}$')
        self.assertEqual(native.snapshot(self.api, SOURCE, self.settings, self.api.event), ticket)
        self.api.pr['body'] = self.review['body'] = 'untrusted'
        self.assertEqual(self.issue(), ticket)

    def test_incomplete_or_bypassed_github_decision_never_counts(self):
        evaluation = self.detail['rule_evaluations'][0]
        self.rejected([(self.detail, 'id', 99), (self.suite, 'result', 'bypass'),
                       (self.suite, 'before_sha', TREE), (self.detail, 'after_sha', HEAD),
                       (self.detail, 'repository_id', 34), (self.detail, 'actor_id', 999),
                       (self.detail, 'ref', 'refs/heads/another'), (evaluation, 'result', 'fail'),
                       (evaluation, 'enforcement', 'evaluate'), (evaluation['rule_source'], 'id', 5),
                       (self.detail, 'rule_evaluations', self.detail['rule_evaluations'][1:])])
        suites = next(iter(self.audit.rows.values()))
        suites.append(self.suite.copy())
        with self.assertRaises(gate.Blocked):
            self.issue()

    def test_require_the_actual_native_policy(self):
        self.rejected([(self.rules, 'target', 'tag'), (self.rules, 'enforcement', 'evaluate'),
                       (self.rules, 'updated_at', NOW), (self.rules, 'bypass_actors', [{'actor_id': 1}]),
                       (self.rules['conditions']['ref_name'], 'include', ['refs/heads/other']),
                       (self.ci_rule, 'strict_required_status_checks_policy', False),
                       (self.ci_rule['required_status_checks'][0], 'integration_id', 123),
                       (self.pr_rule, 'required_approving_review_count', -1),
                       (self.pr_rule, 'dismiss_stale_reviews_on_push', False),
                       (self.pr_rule, 'required_review_thread_resolution', False),
                       (self.codeql, 'tool', 'other'), (self.codeql, 'security_alerts_threshold', 'none'),
                       (self.codeql, 'alerts_threshold', 'none')])

    def test_untrusted_or_missing_reviews_never_count(self):
        self.rejected([(self.review['user'], 'id', gate.OWNER['id']),
                       (self.api.pr['user'], 'id', 7501), (self.review['user'], 'id', 0),
                       (self.review, 'state', 'DISMISSED'), (self.review, 'state', 'COMMENTED'),
                       (self.review, 'commit_id', BEFORE), (self.review, 'submitted_at', '2026-10-31T12:00:00Z'),
                       (self.review, 'submitted_at', '2026-11-02T12:00:00Z')])
        for state in ('DISMISSED', 'CHANGES_REQUESTED', 'PENDING'):
            with self.subTest(state=state), self.assertRaises(gate.Blocked):
                self.api.rows['pulls/95/reviews'] = [self.review, dict(self.review, state=state, user={'id': 409})]
                self.issue()
        self.api.rows['pulls/95/reviews'] = []
        with self.assertRaises(gate.Blocked):
            self.issue()

    def test_review_order_must_be_unambiguous_at_github_precision(self):
        self.rejected([(self.review, 'submitted_at', EARLIER), (self.review, 'submitted_at', NOW)])

    def test_owner_merge_needs_no_second_account_but_cannot_replace_required_reviews(self):
        self.api.rows['pulls/95/reviews'] = []
        self.pr_rule.update(required_approving_review_count=0, dismiss_stale_reviews_on_push=False)
        self.assertEqual(self.issue(), native.snapshot(self.api, SOURCE, self.settings, self.api.event))
        self.api.rows['pulls/95/reviews'].append(dict(self.review, state='CHANGES_REQUESTED'))
        with self.assertRaises(gate.Blocked):
            self.issue()
        self.pr_rule.update(required_approving_review_count=2, dismiss_stale_reviews_on_push=True)
        self.api.rows['pulls/95/reviews'] = [self.review, dict(self.review, id=121)]
        with self.assertRaises(gate.Blocked):
            self.issue()

    def test_no_title_or_report_is_authority_alone(self):
        report = self.report
        app = report['performed_via_github_app']
        self.rejected([(self.commit, 'message', 'Merge without a report'),
                       (self.api.pr, 'title', self.api.pr['title'] + ' edited'),
                       (report, 'body', report['body'] + ' edited'), (report, 'updated_at', NOW),
                       (report, 'issue_url', report['issue_url'] + '0'), (report['user'], 'id', 20),
                       (report, 'author_association', 'CONTRIBUTOR'), (report, 'id', 679),
                       (report, 'performed_via_github_app', None), (app, 'slug', 'fake-app'),
                       (app, 'id', 6445250), (app['owner'], 'id', 1)])
        for rows in ([], [report, report.copy()], [report, dict(report, body=report['body'].replace(
                'APPROVE', 'BLOCKED'))]):
            with patch.dict(self.api.rows, {'issues/95/comments': rows}), self.assertRaises(gate.Blocked):
                self.issue()

    def test_even_a_bound_report_has_to_cover_the_exact_reviewed_candidate(self):
        original = self.report['body']
        for old, new in (('APPROVE', 'CHANGES REQUIRED'), ('APPROVE', 'BLOCKED'), ('#95', '#96'),
                         (HEAD, BEFORE), (BEFORE, TREE), (CANDIDATE, SOURCE),
                         ('read_only_agent', 'COORDINATOR'), ('Checked the full diff.', '')):
            with self.subTest(old=old), patch.dict(self.report, body=original.replace(old, new)):
                self.bind()
                with self.assertRaises(gate.Blocked):
                    self.issue()
        self.bind()
        for when in (EARLIER, NOW, '2026-11-02T00:00:00Z'):
            with patch.dict(self.report, created_at=when, updated_at=when), self.assertRaises(gate.Blocked):
                self.issue()

    def test_coordinator_builds_the_title_from_public_readback_without_authentication(self):
        script = Path(native.__file__)
        result = subprocess.run([sys.executable, '-B', str(script), '--title-suffix'],
                                input=json.dumps(self.report), env={}, text=True, timeout=5,
                                capture_output=True, check=True)
        self.assertEqual(result.stdout.strip(), native.title_suffix(self.report))
        self.assertEqual(result.stderr, '')
        self.assertRegex(result.stdout.strip(), r'^\[HP95:678:[A-Za-z0-9_-]{43}\]$')

    def test_staging_and_ci_inputs_stay_pinned_across_application_changes(self):
        tree = self.api.rows['git/trees/' + SOURCE]['tree']
        self.rejected([(item, 'sha', HEAD) for item in tree if item['path'] not in ('src', 'public')])
        for item in tree:
            if item['path'] in ('src', 'public'):
                item['sha'] = HEAD
                self.assertTrue(self.issue())
                self.rejected([(item, 'mode', '120000'), (item, 'type', 'blob')])
            else:
                with self.subTest(path=item['path']), patch.dict(item, sha=HEAD), self.assertRaises(gate.Blocked):
                    native.snapshot(self.api, SOURCE, self.settings, self.api.event)
        tree.append({'path': '.npmrc', 'mode': '100644', 'type': 'blob', 'sha': TREE})
        with self.assertRaises(gate.Blocked):
            self.issue()

    def test_fail_closed_on_drift_even_if_all_jobs_are_green(self):
        api = self.api
        paths = api.rows['git/trees/' + SOURCE]
        self.rejected([(api.event, 'forced', True), (api.event, 'before', HEAD),
                       (api.pr, 'merged', False), (api.pr, 'merge_commit_sha', HEAD),
                       (self.comparison['merge_base_commit'], 'sha', HEAD),
                       (api.rows['commits/' + HEAD]['commit']['tree'], 'sha', SOURCE),
                       (paths['tree'][0], 'sha', HEAD), (paths, 'truncated', True),
                       (api.rows['commits/' + CANDIDATE]['commit']['tree'], 'sha', HEAD),
                       (self.settings, 'HP93_APPROVED_HEAD', SOURCE), (self.settings, gate.SWITCH, ''),
                       (self.settings, 'GITHUB_RUN_ATTEMPT', '2'), (api.pr_security, 'run_attempt', 2),
                       (api.deploy, 'run_attempt', 2), (self.workflow, 'state', 'disabled_manually'),
                       (api.rows['branches/develop']['commit'], 'sha', HEAD),
                       (api.native, 'conclusion', 'skipped'), (api.security, 'conclusion', 'failure'),
                       (api.pr_validation, 'conclusion', 'cancelled'),
                       (api.rows['actions/runs/10/attempts/1/jobs'][0], 'conclusion', 'neutral')])

    def test_only_incomplete_develop_ci_can_wait(self):
        self.api.security.update(status='queued', conclusion=None)
        with self.assertRaises(gate.Pending):
            self.issue()
        self.api.security.update(status='completed', conclusion='cancelled')
        with self.assertRaises(gate.Blocked) as exc:
            self.issue()
        self.assertNotIsInstance(exc.exception, gate.Pending)

    def test_minted_receipt_and_fresh_transport_decision(self):
        with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
            event, output = Path(d) / 'event.json', Path(d) / 'out'
            event.write_text(json.dumps(self.api.event))
            env = dict(self.settings, GITHUB_EVENT_PATH=str(event), GITHUB_OUTPUT=str(output),
                       APP_SLUG='hp-admission-1146646574', RULES_TOKEN='rules-test', GH_TOKEN='read-test')
            stack.enter_context(patch.dict(os.environ, env, clear=True))
            stack.enter_context(patch.object(gate, 'GitHub', side_effect={
                'read-test': self.api, 'rules-test': self.audit}.__getitem__))
            git = stack.enter_context(patch.object(subprocess, 'check_output', return_value=fixture.POLICY.revision.encode()))
            connect = stack.enter_context(patch.object(subprocess, 'Popen'))
            self.assertEqual(native.main(), 0)
            os.environ['HP95_RECEIPT'] = output.read_text().strip().split('=', 1)[1]
            del os.environ['RULES_TOKEN']
            git.return_value = SOURCE.encode()
            # Stop at the first missing SSH setting. No real connection or key.
            with self.assertRaisesRegex(KeyError, 'VPS_HOST'):
                transport.deliver(SOURCE)
            for obj, key, value in [(self.review, 'state', 'DISMISSED'), (self.report, 'id', 1002),
                                    (self.workflow, 'state', 'disabled_manually'),
                                    (self.approved, 'conclusion', 'skipped'),
                                    (self.api.native, 'conclusion', 'failure'),
                                    (self.api.rows['branches/develop']['commit'], 'sha', HEAD),
                                    (os.environ, 'HP95_RECEIPT', 'sha256:' + '0' * 64)]:
                with self.subTest(key=key), patch.dict(obj, {key: value}), self.assertRaises(gate.Blocked):
                    transport.deliver(SOURCE)
            with patch.dict(os.environ, {gate.SWITCH: native.DRY}), self.assertRaisesRegex(ValueError, 'activation'):
                transport.deliver(SOURCE)
            self.assertEqual(git.call_args.kwargs['env'], {'PATH': '/usr/bin:/bin'})
            connect.assert_not_called()

    def test_real_job_conditions_after_skipped_failed_or_cancelled_jobs(self):
        jobs = load(gate.DEPLOY.split('/')[-1])['jobs']
        context = dict(event_name='push', ref=native.REF, repository=gate.REPOSITORY, active=True,
                       activation='success', validation='success', deploy='success',
                       mode=native.LIVE, admission='success', receipt=self.issue())

        def permits(job, **overrides):
            expr = jobs[job]['if'].replace('!cancelled()', 'github.active')
            expr = expr.replace('vars.' + gate.SWITCH, 'github.mode')
            expr = expr.replace('needs.admission.outputs.receipt', 'github.receipt')
            for name in ('activation', 'validation', 'admission', 'deploy'):
                expr = expr.replace(f'needs.{name}.result', 'github.' + name)
            return evaluate_condition(expr, {**context, **overrides})

        self.assertTrue(permits('deploy'))
        self.assertTrue(permits('smoke'))
        self.assertFalse(permits('admission', mode=''))
        self.assertTrue(permits('deploy', mode='', admission='skipped', receipt=''))
        self.assertFalse(permits('deploy', mode='', admission='failure'))
        self.assertFalse(permits('deploy', mode='unknown'))
        self.assertTrue(permits('admission', mode=native.DRY))
        self.assertFalse(permits('deploy', mode=native.DRY))
        self.assertFalse(permits('deploy', receipt=''))
        for job in ('smoke', 'deploy'):
            for bad in (dict(active=False), dict(ref='refs/heads/master'),
                        dict(event_name='pull_request'), dict(repository='other/repo')):
                self.assertFalse(permits(job, **bad))
        for status in ('failure', 'cancelled', 'skipped', 'pending'):
            self.assertFalse(permits('smoke', deploy=status))
            for need in ('activation', 'validation', 'admission'):
                self.assertFalse(permits('deploy', **{need: status}))

    def test_dry_run_and_real_shell_gate_cannot_fall_back(self):
        jobs = load(gate.DEPLOY.split('/')[-1])['jobs']
        preflight = jobs['activation']['steps'][0]['run']
        last = jobs['deploy']['steps'][0]['run']
        def ok(script, **values):
            return subprocess.run(['bash', '-c', script], env={**self.settings, **values},
                                  timeout=5, capture_output=True).returncode == 0
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        event = Path(tmp.name) / 'push.json'
        self.settings['GITHUB_EVENT_PATH'] = str(event)
        for message in ('Direct push', 'Merge without review', self.commit['message'] + ' edited'):
            event.write_text(json.dumps(dict(self.api.event, head_commit=dict(id=SOURCE, message=message))))
            self.assertFalse(ok(preflight))
        event.write_text(json.dumps(dict(self.api.event, head_commit=dict(id=SOURCE, message=self.commit['message']))))
        self.assertTrue(ok(preflight))
        self.assertTrue(ok(preflight, HP95_STAGING_AUTODEPLOY=native.DRY))
        for key, value in [('HP93_APPROVED_HEAD', SOURCE), ('HP95_RULESET_ID', 'invalid'),
                           ('HP95_POLICY_SHA', 'develop'), ('HP95_STAGING_AUTODEPLOY', 'native-rules-v1'),
                           ('GITHUB_REF_PROTECTED', 'false'), ('GITHUB_RUN_ATTEMPT', '2'), ('RUNNER_DEBUG', '1')]:
            self.assertFalse(ok(preflight, **{key: value}))
        self.assertTrue(ok(last, HP95_RECEIPT=self.issue()))
        self.assertFalse(ok(last, HP95_RECEIPT=''))
        self.settings[gate.SWITCH] = native.DRY
        self.assertFalse(ok(last, HP95_RECEIPT=self.issue()))
        with self.assertRaises(gate.Blocked):
            native.snapshot(self.api, SOURCE, self.settings, self.api.event)
