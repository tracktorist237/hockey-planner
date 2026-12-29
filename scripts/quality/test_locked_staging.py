"""Only local API fixtures. No Actions dispatch, app token, SSH or live deploy."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import deploy_frontend_ssh as transport
import locked_staging as locked
import staging_admission as gate
import test_native_admission as native_fixture
from test_staging_admission import BEFORE, HEAD, SOURCE
from test_workflows import load


class ControllerTests(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = native_fixture.NativeTests()
        fixture.setUp()
        self.api, self.audit = fixture.api, fixture.audit
        self.rows = rows = self.api.rows
        self.policy = policy = fixture.settings['HP95_POLICY_SHA']
        branch = 'hp95-' + policy
        ref = 'refs/heads/' + branch
        self.env = dict(fixture.settings, HP95_STAGING_AUTODEPLOY=locked.LIVE,
                        GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_ACTOR=locked.BOT,
                        GITHUB_TRIGGERING_ACTOR=locked.BOT, GITHUB_ACTOR_ID='41898282',
                        GITHUB_REPOSITORY_ID=str(gate.REPOSITORY_ID), GITHUB_REF=ref,
                        GITHUB_SHA=policy, GITHUB_WORKFLOW_SHA=policy, GITHUB_RUN_ID='91',
                        GITHUB_WORKFLOW_REF=f'{gate.REPOSITORY}/.github/workflows/{locked.WORKFLOW}@{ref}')
        self.inputs = {'parent': '10', 'source': SOURCE}
        self.workflow = rows['actions/workflows/' + locked.WORKFLOW] = {'state': 'active'}
        self.branch = rows['branches/' + branch] = {'protected': True, 'commit': {'sha': policy}}
        self.lock = rows['rules/branches/' + branch] = [
            {'ruleset_source_type': 'Repository', 'ruleset_source': gate.REPOSITORY, 'type': kind, 'ruleset_id': 43}
            for kind in ('creation', 'update', 'deletion')]
        self.lock_rule = rows['rulesets/43'] = dict(fixture.rules, id=43,
                conditions={'ref_name': {'include': [ref], 'exclude': []}}, bypass_actors=[])
        self.parent_jobs = jobs = rows['actions/runs/10/attempts/1/jobs']
        jobs.pop()  # No native admission in the push workflow.
        jobs.extend([dict(jobs[0], id=501, name=locked.ACTIVATION),
                     dict(jobs[0], id=502, name=locked.DISPATCH)])
        self.waiter = dict(jobs[0], name=f'HP95 91 {BEFORE} {locked.LIVE}', id=503,
                           status='in_progress', conclusion=None, completed_at=None)
        jobs.append(self.waiter)
        self.child = rows['actions/runs/91'] = self.api.run(
            91, policy, '.github/workflows/' + locked.WORKFLOW, 'workflow_dispatch', branch)
        self.child.update(status='in_progress', conclusion=None)
        self.api.add_jobs(self.child, {'guard', 'admission'})

    def check(self, stage='guard'):
        return locked.inspect_run(self.api, self.env, self.inputs, stage,
                                  audit=self.audit if stage == 'admission' else None)

    def rejected(self, changes, stage='guard'):
        for row, key, value in changes:
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}):
                with self.assertRaises((gate.Blocked, KeyError)):
                    self.check(stage)

    def test_owner_push_guard_rules_and_transport_share_one_decision(self):
        self.env['HP95_RECEIPT'] = receipt = self.check()
        self.assertRegex(receipt, r'^sha256:[0-9a-f]{64}$')
        self.assertEqual(self.check('admission'), receipt)
        self.assertEqual(self.check('deploy'), receipt)
        self.assertNotEqual(self.env['GITHUB_SHA'], SOURCE)

    def test_manual_request_and_noncanonical_ref_never_request_environments(self):
        for key, value in [('GITHUB_RUN_ATTEMPT', '2'), ('GITHUB_ACTOR', 'tracktorist237'),
                           ('GITHUB_TRIGGERING_ACTOR', 'someone'), ('GITHUB_ACTOR_ID', '1'),
                           ('GITHUB_REF', 'refs/heads/develop'), ('GITHUB_REF_PROTECTED', 'false'),
                           ('GITHUB_WORKFLOW_REF', 'other'), ('GITHUB_WORKFLOW_SHA', SOURCE),
                           ('GITHUB_EVENT_NAME', 'push'), ('GITHUB_REPOSITORY_ID', '42'),
                           ('GITHUB_REPOSITORY', 'other/repo'), ('RUNNER_DEBUG', '1'),
                           ('HP93_APPROVED_HEAD', SOURCE), ('HP95_POLICY_SHA', HEAD),
                           (gate.SWITCH, ''), (gate.SWITCH, 'owner-merge-v1')]:
            self.rejected([(self.env, key, value)])

    def test_lock_and_kill_switch_are_mandatory(self):
        self.rejected([(self.branch, 'protected', False), (self.branch['commit'], 'sha', SOURCE),
                       (self.workflow, 'state', 'disabled_manually'),
                       (self.fixture.workflow, 'state', 'disabled_manually'),
                       (self.lock_rule, 'bypass_actors', [{'actor_id': 123}]),
                       (self.lock_rule, 'enforcement', 'evaluate'), (self.lock[1], 'ruleset_id', 42),
                       (self.lock_rule['conditions']['ref_name'], 'include', ['refs/heads/*']),
                       (self.lock[1], 'parameters', {'update_allows_fetch_and_merge': True})])
        for rule in self.lock:
            self.rejected([(rule, 'type', 'non_fast_forward'), (rule, 'ruleset_source', 'other/repo')])

    def test_wrong_response_id_stale_parent_and_changed_before_are_rejected(self):
        self.rejected([(self.env, 'GITHUB_RUN_ID', '92'), (self.inputs, 'source', HEAD),
                       (self.inputs, 'parent', '10?other'), (self.inputs, 'before', BEFORE),
                       (self.waiter, 'name', f'HP95 91 {HEAD} {locked.LIVE}'),
                       (self.waiter, 'name', f'HP95 91 {BEFORE} {locked.DRY}'),
                       (self.waiter, 'run_id', 30), (self.waiter, 'status', 'completed'),
                       (self.waiter, 'run_attempt', 2), (self.waiter, 'head_sha', HEAD),
                       (self.api.deploy, 'run_attempt', 2), (self.api.deploy, 'status', 'completed'),
                       (self.api.deploy, 'path', 'other'), (self.api.deploy, 'event', 'pull_request'),
                       (self.api.deploy, 'head_branch', 'master'), (self.api.deploy, 'actor', {})])
        self.parent_jobs.append(self.waiter.copy())
        with self.assertRaises(gate.Blocked):
            self.check()

    def test_dispatch_race_only_guard_can_wait(self):
        with patch.dict(self.waiter, status='queued'), self.assertRaises(gate.Pending):
            self.check()
        self.parent_jobs.pop()
        with self.assertRaises(gate.Pending):
            self.check()

    def test_skipped_validation_or_dispatch_and_changed_controls_fail(self):
        for job in self.parent_jobs[:3]:
            self.rejected([(job, 'conclusion', 'skipped'), (job, 'status', 'queued')])
        self.rejected([(self.rows['git/trees/' + SOURCE]['tree'][0], 'sha', HEAD),
                       (self.fixture.report, 'body', 'changed'), (self.api.security, 'conclusion', 'failure')])

    def test_applied_rules_checked_by_app_before_deploy(self):
        self.env['HP95_RECEIPT'] = self.check()
        self.rejected([(self.fixture.detail, 'result', 'bypass'),
                       (self.fixture.suite, 'actor_id', 2), (self.env, 'HP95_RECEIPT', 'wrong')], 'admission')

    def test_replay_revocation_or_failed_reader_block_transport(self):
        self.env['HP95_RECEIPT'] = self.check()
        jobs = self.rows['actions/runs/91/attempts/1/jobs']
        self.rejected([(self.child, 'run_attempt', 2), (self.child, 'head_branch', 'develop'),
                       (self.child, 'status', 'completed'), (self.workflow, 'state', 'disabled_manually'),
                       (self.env, 'HP95_RECEIPT', 'wrong'), (self.api.deploy, 'status', 'completed'),
                       (self.rows['branches/develop']['commit'], 'sha', HEAD),
                       (self.fixture.report, 'body', 'withdrawn'), (self.waiter, 'id', 701),
                       (jobs[0], 'conclusion', 'skipped'), (jobs[1], 'conclusion', 'failure')], 'deploy')

    def test_verification_mode_cannot_open_ssh(self):
        self.env[gate.SWITCH] = locked.DRY
        self.waiter['name'] = f'HP95 91 {BEFORE} {locked.DRY}'
        self.env['HP95_RECEIPT'] = self.check()
        self.assertEqual(self.check('admission'), self.env['HP95_RECEIPT'])
        with self.assertRaises(gate.Blocked):
            self.check('deploy')
        with patch.dict(os.environ, self.env, clear=True), self.assertRaises(ValueError):
            transport.deliver(SOURCE)

    def test_transport_checks_the_real_event_before_accessing_ssh(self):
        self.env.update(GH_TOKEN='fixture', HP95_RECEIPT=self.check())
        with tempfile.TemporaryDirectory() as d:
            event = Path(d) / 'dispatch.json'
            event.write_text(json.dumps({'inputs': self.inputs}))
            self.env['GITHUB_EVENT_PATH'] = str(event)
            with (patch.dict(os.environ, self.env, clear=True), patch.object(gate, 'GitHub', return_value=self.api),
                  patch.object(subprocess, 'check_output', return_value=self.policy.encode()),
                  patch.object(subprocess, 'Popen') as connect):
                with self.assertRaisesRegex(KeyError, 'VPS_HOST'):
                    transport.deliver(SOURCE)  # Only an admitted source reaches this lookup.
                for wrong in (self.policy, HEAD):
                    with self.assertRaises(gate.Blocked):
                        transport.deliver(wrong)
                self.waiter['status'] = 'completed'
                with self.assertRaises(gate.Blocked):
                    transport.deliver(SOURCE)
                connect.assert_not_called()

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.push = load('deploy-staging-vps.yml')['jobs']
        self.workflow = load(locked.WORKFLOW)
        self.jobs = self.workflow['jobs']
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = dict(GITHUB_RUN_ID='10', GITHUB_RUN_ATTEMPT='1', GITHUB_SHA=SOURCE,
                        GITHUB_EVENT_PATH=str(self.root / 'event.json'), GITHUB_REPOSITORY_ID='1146646574',
                        GITHUB_WORKFLOW_REF=f'{gate.REPOSITORY}/{gate.DEPLOY}@refs/heads/develop',
                        GITHUB_WORKFLOW_SHA=SOURCE, GITHUB_OUTPUT=str(self.root / 'output'),
                        GITHUB_STEP_SUMMARY=str(self.root / 'summary'), POLICY=HEAD,
                        CHILD='91', GH_TOKEN='fixture', MODE=locked.LIVE)
        self.event = dict(ref=locked.native.REF, before=BEFORE, after=SOURCE,
                          created=False, deleted=False, forced=False,
                          sender=gate.OWNER, repository=dict(id=gate.REPOSITORY_ID, full_name=gate.REPOSITORY))

    def shell(self, name, stub):
        Path(self.env['GITHUB_EVENT_PATH']).write_text(json.dumps(self.event))
        body = self.push[name]['steps'][0]['run']
        return subprocess.run(['bash', '-c', stub + '\n' + body], env=self.env, cwd=self.root,
                              capture_output=True, timeout=5)

    def test_only_one_checkout_free_post_pins_ref_and_transmits_no_credentials_as_inputs(self):
        # Shell functions intercept both commands. No real network on any path.
        stub = """curl() {
            echo called >> calls
            while (($#)); do
              if [[ "$1" == --data ]]; then printf '%s' "$2" > data; fi
              shift
            done
            echo '{"workflow_run_id":91}'
        }"""
        r = self.shell('dispatch', stub)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.root / 'calls').read_text(), 'called\n')
        self.assertEqual((self.root / 'output').read_text(), 'child=91\n')
        self.assertEqual(json.loads((self.root / 'data').read_text()),
                         {'ref': 'hp95-' + HEAD, 'inputs': {'parent': '10', 'source': SOURCE}})
        for change in (dict(forced=True), dict(created=True), dict(deleted=True),
                       dict(sender={'id': 42}), dict(ref='refs/heads/master'), dict(after=HEAD)):
            with patch.dict(self.event, change):
                self.assertNotEqual(self.shell('dispatch', stub).returncode, 0)
        with patch.dict(self.env, GITHUB_RUN_ATTEMPT='2'):
            self.assertNotEqual(self.shell('dispatch', stub).returncode, 0)
        self.assertEqual((self.root / 'calls').read_text(), 'called\n')

    def test_missing_dispatch_result_is_never_retried_or_guessed(self):
        for result in ('return 28', "echo '{}'", """echo '{"workflow_run_id": "91"}'"""):
            r = self.shell('dispatch', 'curl() { echo called >> calls; ' + result + '; }')
            self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.root / 'calls').read_text().splitlines(), ['called'] * 3)
        self.assertFalse((self.root / 'output').exists())

    def test_waiter_checks_exact_child_and_all_terminal_jobs(self):
        run = dict(id=91, run_attempt=1, head_sha=HEAD, head_branch='hp95-' + HEAD,
                   event='workflow_dispatch', repository={'id': gate.REPOSITORY_ID},
                   path='.github/workflows/' + locked.WORKFLOW, status='completed', conclusion='success')
        jobs = [dict(name=name, head_sha=HEAD, status='completed', run_attempt=1, conclusion='success')
                for name in ('guard', 'admission', 'deploy', 'smoke')]

        def passes(total=None):
            (self.root / 'run').write_text(json.dumps(run))
            (self.root / 'jobs').write_text(json.dumps(dict(total_count=total or len(jobs), jobs=jobs)))
            stub = 'gh() { if [[ "$2" == */91 ]]; then cat run; elif [[ "$2" == */91/attempts/1/jobs ]]; then cat jobs; else return 1; fi; }'
            return self.shell('await-controller', stub).returncode == 0

        self.assertTrue(passes())
        self.assertFalse(passes(total=5))
        with patch.dict(self.env, MODE='unexpected'):
            self.assertFalse(passes())
        for data, key, wrong in [(run, 'head_sha', SOURCE), (run, 'run_attempt', 2),
                                 (run, 'id', 92), (run, 'conclusion', 'failure'),
                                 (jobs[2], 'conclusion', 'skipped'), (jobs[3], 'conclusion', 'failure'),
                                 (jobs[3], 'name', 'deploy'), (jobs[1], 'run_attempt', 2),
                                 (jobs[1], 'status', 'queued'), (jobs[1], 'head_sha', SOURCE)]:
            with self.subTest(key=key, wrong=wrong), patch.dict(data, {key: wrong}):
                self.assertFalse(passes())
        self.env['MODE'] = locked.DRY
        self.assertFalse(passes())
        jobs[2]['conclusion'] = jobs[3]['conclusion'] = 'skipped'
        self.assertTrue(passes())
        jobs.pop()
        self.assertFalse(passes())

    def test_controller_cannot_inherit_repository_production_credentials(self):
        deploy = self.jobs['deploy']
        mapping = deploy['steps'][-1]['env']
        for key in ('VPS_HOST', 'VPS_USER', 'VPS_SSH_KEY'):
            self.assertEqual(mapping[key], '${{ secrets.HP95_STAGING_' + key + ' }}')
            self.assertNotIn('SECRETS.' + key, str(self.workflow).upper())
        self.assertEqual(mapping['STAGING_KNOWN_HOSTS'], '${{ secrets.STAGING_KNOWN_HOSTS }}')
        self.assertEqual(str(deploy).count('secrets.'), 4)
        # An unset Actions secret resolves to an empty string. Reject each
        # missing value before writing files or starting any SSH subprocess.
        for missing in transport.SECRETS:
            values = {name: 'fixture' for name in transport.SECRETS}
            values[missing] = ''
            values[gate.SWITCH] = locked.LIVE
            with (self.subTest(missing=missing), patch.object(transport.sys, 'platform', 'linux'),
                  patch.dict(os.environ, values, clear=True),
                  patch.object(locked, 'recheck') as checked, patch.object(subprocess, 'Popen') as connect):
                with self.assertRaisesRegex(ValueError, 'Missing connection prerequisite'):
                    transport.deliver(SOURCE)
                checked.assert_called_once_with(SOURCE)
                connect.assert_not_called()

    def test_only_trusted_controller_consumes_environments_on_the_locked_ref(self):
        self.assertEqual(set(self.workflow[True]), {'workflow_dispatch'})
        self.assertEqual(set(self.workflow[True]['workflow_dispatch']['inputs']), {'source', 'parent'})
        self.assertEqual(self.workflow['permissions'], {})
        self.assertFalse(self.workflow['concurrency']['cancel-in-progress'])
        self.assertEqual(set(self.jobs), {'guard', 'admission', 'deploy', 'smoke'})
        self.assertEqual(self.workflow['env']['EXPECTED_SHA'], '$' + '{{ inputs.source }}')
        self.assertNotIn('environment', self.jobs['guard'])
        self.assertNotIn('secrets.', str(self.jobs['guard']))
        self.assertEqual(self.jobs['admission']['needs'], 'guard')
        self.assertEqual(self.jobs['deploy']['needs'], 'admission')
        self.assertEqual(self.jobs['smoke']['needs'], 'deploy')
        self.assertEqual(self.jobs['admission']['environment'], {'name': 'hp95-admission', 'deployment': False})
        for name, job in self.jobs.items():
            self.assertIn('github.run_attempt == 1', job['if'])
            self.assertEqual(set(job['permissions'].values()), {'read'})
            self.assertEqual(job['runs-on'], 'ubuntu-latest')
            self.assertNotIn('continue-on-error', job)
            if name in ('deploy', 'smoke'):
                self.assertIn("vars.HP95_STAGING_AUTODEPLOY == 'locked-v1'", job['if'])
                self.assertEqual(job['environment'], 'staging-smoke')
            self.assertEqual(job['steps'][0]['with'], {'ref': '$' + '{{ github.sha }}', 'persist-credentials': False})
            for step in job['steps']:
                self.assertNotIn('continue-on-error', step)
                if 'uses' in step:
                    self.assertRegex(step['uses'], r'^actions/[\w-]+@[0-9a-f]{40}$')
                if 'run' in step:
                    self.assertNotIn('$' + '{{', step['run'])
                    self.assertNotIn('if', step)
            self.assertNotIn('inputs.', str(job))
        self.assertIn('needs.guard.outputs.receipt', str(self.jobs['admission']))
        self.assertIn('needs.admission.outputs.receipt', str(self.jobs['deploy']))
        self.assertIn('deploy_frontend_ssh.py --expected-sha "$EXPECTED_SHA"', str(self.jobs['deploy']))
        self.assertIn('smoke.py --kind frontend --expected "$EXPECTED_SHA"', str(self.jobs['smoke']))
        self.assertNotIn('VPS_', str(self.jobs['smoke']) + str(self.jobs['admission']))
        self.assertNotIn('HP95_APP_PRIVATE_KEY', str(self.jobs['deploy']) + str(self.jobs['smoke']))
        self.assertNotIn('STAGING_DIAGNOSTIC', str(self.jobs['deploy']))
        self.assertIn('github.event.before', self.push['await-controller']['name'])
        self.assertIn('needs.dispatch.outputs.child', self.push['await-controller']['name'])
        self.assertIn('vars.HP95_STAGING_AUTODEPLOY', self.push['await-controller']['name'])
