"""Trigger/dependency/secret contracts; production and PR isolation stay intact."""
import copy
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[2]
GUARD = "github.event_name == 'push' && github.ref == 'refs/heads/develop' && github.repository == 'tracktorist237/hockey-planner'"


def load(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text(encoding='utf-8'))


def verify(staging, validation):
    assert staging.get('on', staging.get(True)) == {'push': {'branches': ['develop']}}
    assert staging['permissions'] == {'contents': 'read'}
    assert staging['concurrency'] == {'group': 'frontend-staging', 'cancel-in-progress': False}
    assert set(staging['jobs']) == {'validation', 'activation', 'deploy', 'smoke'}
    assert staging['jobs']['validation'] == {'uses': './.github/workflows/validate.yml'}
    activation = staging['jobs']['activation']
    assert set(activation) == {'name', 'needs', 'if', 'runs-on', 'permissions', 'timeout-minutes', 'steps'}
    assert activation['needs'] == 'validation' and activation['if'] == GUARD
    assert activation['permissions'] == {} and activation['runs-on'] == 'ubuntu-latest'
    assert activation['timeout-minutes'] == 2 and len(activation['steps']) == 1
    preflight = activation['steps'][0]
    assert set(preflight) == {'name', 'env', 'shell', 'run'} and preflight['shell'] == 'bash'
    assert 'secrets.' not in str(activation) and '${{' not in preflight['run']
    deploy, smoke = [staging['jobs'][key] for key in ('deploy', 'smoke')]
    assert deploy['needs'] == ['validation', 'activation'] and deploy['if'] == GUARD
    assert 'staging_admission.py' not in str(staging) and 'github.token' not in str(staging)
    assert deploy['environment'] == smoke['environment'] == 'staging-smoke'
    assert smoke['needs'] == 'deploy' and smoke['if'] == GUARD
    for job in (deploy, smoke):
        assert 'permissions' not in job
        assert not job.get('continue-on-error', False)
        for step in job['steps']:
            if not step.get('uses', '').startswith('actions/upload-artifact'):
                assert 'if' not in step and not step.get('continue-on-error', False)
        checkout = next(step for step in job['steps'] if step.get('uses', '').startswith('actions/checkout'))
        assert checkout['with'] == {'ref': '${{ github.sha }}', 'persist-credentials': False}
    # HP-93 gate runs before checkout. The transport repeats it before reading secrets.
    steps = deploy['steps']
    assert len(steps) == 4 and steps[1]['uses'] == 'actions/checkout@v4'
    assert steps[2]['uses'] == 'actions/setup-python@v5'
    gate, command = steps[0], steps[-1]
    assert gate['shell'] == 'bash'
    assert gate['run'].splitlines() == [
        'set -euo pipefail',
        'test -z "$HP95_STAGING_AUTODEPLOY"',
        '[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ && "$EXPECTED_SHA" != ' + '0' * 40 + ' ]]',
        'test "$HP93_APPROVED_HEAD" = "$EXPECTED_SHA"']
    assert gate['env'] == {'EXPECTED_SHA': '${{ github.sha }}',
                           'HP93_APPROVED_HEAD': '${{ vars.HP93_APPROVED_HEAD }}',
                           'HP95_STAGING_AUTODEPLOY': '${{ vars.HP95_STAGING_AUTODEPLOY }}'}
    assert preflight['env'] == gate['env']
    assert command['run'] == 'python scripts/quality/deploy_frontend_ssh.py --expected-sha "$EXPECTED_SHA"'
    assert command['env'] == {**gate['env'],
        **{key: '${{ secrets.' + key + ' }}' for key in ('VPS_HOST', 'VPS_USER', 'VPS_SSH_KEY', 'STAGING_KNOWN_HOSTS')}}
    assert 'secrets.' not in str({key: value for key, value in deploy.items() if key != 'steps'})
    assert all('secrets.' not in str(step) for step in steps[:-1])
    assert all('ssh-action' not in step.get('uses', '') for step in steps)
    command = next(step for step in smoke['steps'] if 'smoke.py' in step.get('run', ''))
    assert '--kind frontend --expected "$EXPECTED_SHA"' in command['run']
    assert command['env']['EXPECTED_SHA'] == '${{ github.sha }}'
    assert command['env']['STAGING_DIAGNOSTIC_KEY'] == '${{ secrets.STAGING_DIAGNOSTIC_KEY }}'
    backend = next(step for step in smoke['steps'] if step.get('with', {}).get('repository'))
    assert backend['with']['ref'] == '662df5e4c03902df821385c50c424072a985c0a5'
    for step in smoke['steps']:
        if step.get('uses', '').startswith('actions/upload-artifact'):
            assert step['with']['path'] in ('staging-smoke/summary.json', 'staging-smoke/browser/')
            assert 'hashFiles' in step['if'] and step['with']['retention-days'] == 7
    job = validation['jobs']['validate']
    assert not job.get('continue-on-error', False)
    assert job['steps'][0]['with'] == {'ref': '${{ github.sha }}', 'fetch-depth': 0, 'persist-credentials': False}
    backend_checkout = next(step for step in job['steps'] if step.get('with', {}).get('repository'))
    assert backend_checkout['with']['fetch-depth'] == 0, 'HP-75 historical migration fixture needs complete history'
    commands = []
    for step in job['steps']:
        if 'run' in step:
            assert not step.get('continue-on-error', False) and 'if' not in step
            assert '|| true' not in step['run']
            commands.append(step['run'])
    joined = '\n'.join(commands)
    for required in ('git diff --check', 'npm ci', 'npm test -- --watchAll=false', 'npm run build',
                     'npm run e2e:ci', 'playwright install --with-deps chromium webkit',
                     'node scripts/staging/test-local.cjs', 'test_staging_smoke.py'):
        assert required in joined
    pr = load('frontend-pr-checks.yml')
    assert pr['jobs']['validation'] == {'uses': './.github/workflows/validate.yml'}
    assert pr['permissions'] == validation['permissions'] == {'contents': 'read'}
    for workflow in (pr, validation):
        assert 'pull_request_target' not in workflow.get('on', workflow.get(True, {}))
        assert 'VPS_' not in str(workflow) and 'STAGING_KNOWN_HOSTS' not in str(workflow)
        for job in workflow['jobs'].values():
            assert 'environment' not in job and 'secrets' not in job and 'secrets.' not in str(job)


class WorkflowGateTests(unittest.TestCase):
    def test_preflight_stops_before_environment_and_prints_only_public_context(self):
        import tempfile
        job = load('deploy-staging-vps.yml')['jobs']['activation']
        expected = 'a' * 40
        for source, approved, switch, ok in (
                (expected, expected, '', True), (expected, None, '', False),
                (expected, '', '', False), (expected, 'b' * 40, '', False),
                (expected, expected.upper(), '', False), (expected, expected + '\n', '', False),
                (expected, 'PRIVATE_VALUE', '', False), (expected, expected, 'PRIVATE_SWITCH', False),
                ('', '', '', False), ('0' * 40, '0' * 40, '', False),
                ('PRIVATE_SOURCE', 'PRIVATE_SOURCE', '', False)):
            with self.subTest(source=source, approved=approved, switch=switch), tempfile.TemporaryDirectory() as d:
                summary = Path(d) / 'summary'
                env = {'EXPECTED_SHA': source, 'HP95_STAGING_AUTODEPLOY': switch,
                       'GITHUB_STEP_SUMMARY': str(summary)}
                if approved is not None:
                    env['HP93_APPROVED_HEAD'] = approved
                result = subprocess.run(['bash', '-c', job['steps'][0]['run']], env=env,
                                        text=True, capture_output=True, timeout=5)
                self.assertEqual(result.returncode == 0, ok)
                report = summary.read_text() if summary.exists() else ''
                self.assertNotIn('PRIVATE_', report + result.stderr + result.stdout)
                if source == expected and not ok and not switch:
                    self.assertIn(expected, report)
                    self.assertIn('Re-run failed jobs', report)
                    self.assertNotIn('b' * 40, report)
                else:
                    self.assertFalse(report)

    def test_isolated_backend_host_uses_required_sdk_family(self):
        # dotnet resolves global.json from e2e/run.cjs's frontend cwd. Merely
        # installing SDK 10 does not stop a runner selecting preinstalled SDK 11.
        result = subprocess.run(['dotnet', '--version'], cwd=ROOT, check=True,
                                capture_output=True, text=True, timeout=30)
        self.assertRegex(result.stdout.strip(), r'^10\.0\.\d+$')

    def test_workflows_parse_and_deploy_is_gated(self):
        for path in (ROOT / '.github/workflows').glob('*.yml'):
            self.assertIsInstance(yaml.safe_load(path.read_text(encoding='utf-8')), dict)
        verify(load('deploy-staging-vps.yml'), load('validate.yml'))

    def test_only_exact_manual_approval_passes_the_actual_shell_gate(self):
        script = load('deploy-staging-vps.yml')['jobs']['deploy']['steps'][0]['run']
        sha = 'a' * 40
        for expected, approved, switch, allowed in (
                (sha, sha, '', True), (sha, None, '', False), (sha, '', '', False), (sha, 'b' * 40, '', False),
                (sha, sha + '\n', '', False), ('', '', '', False), ('develop', 'develop', '', False),
                ('0' * 40, '0' * 40, '', False), (sha, sha, 'protected-develop-merged-pr-v1', False),
                (sha, sha, 'false', False)):
            with self.subTest(expected=expected, approved=approved, switch=switch):
                env = {'EXPECTED_SHA': expected, 'HP95_STAGING_AUTODEPLOY': switch}
                if approved is not None:
                    env['HP93_APPROVED_HEAD'] = approved
                result = subprocess.run(['bash', '-c', script], timeout=10, capture_output=True, env=env)
                self.assertEqual(result.returncode == 0, allowed)
                self.assertEqual(result.stdout, b'')

    def test_gate_and_secret_order_mutations_are_detected(self):
        original, validation = load('deploy-staging-vps.yml'), load('validate.yml')
        mutations = (
            lambda w: w['concurrency'].update({'cancel-in-progress': True}),
            lambda w: w['jobs'].update(admission={'environment': 'staging-smoke'}),
            lambda w: w['jobs']['activation'].update(environment='staging-smoke'),
            lambda w: w['jobs']['activation'].update(permissions={'actions': 'read'}),
            lambda w: w['jobs']['activation'].update({'continue-on-error': True}),
            lambda w: w['jobs']['activation'].update(needs=[]),
            lambda w: w['jobs']['activation']['steps'][0]['env'].update(HP93_APPROVED_HEAD='${{ github.sha }}'),
            lambda w: w['jobs']['activation']['steps'].append({'uses': 'actions/checkout@v4'}),
            lambda w: w['jobs']['deploy'].update(needs='validation'),
            lambda w: w['jobs']['deploy'].update(permissions={'actions': 'write'}),
            lambda w: w['jobs']['deploy'].update(needs=[]),
            lambda w: w['jobs']['deploy'].update({'if': 'always()'}),
            lambda w: w['jobs']['deploy'].pop('environment'),
            lambda w: w['jobs']['deploy'].update(environment='unprotected'),
            lambda w: w['jobs']['deploy'].update({'continue-on-error': True}),
            lambda w: w['jobs']['deploy'].update(env={'PIN': '${{ secrets.STAGING_KNOWN_HOSTS }}'}),
            lambda w: w['jobs']['deploy']['steps'][0].update(env={'PIN': '${{ secrets.STAGING_KNOWN_HOSTS }}'}),
            lambda w: w['jobs']['deploy']['steps'][-2].update({'if': 'always()'}),
            lambda w: w['jobs']['deploy']['steps'][0].update(run='true'),
            lambda w: w['jobs']['deploy']['steps'][0]['env'].update(HP95_STAGING_AUTODEPLOY=''),
            lambda w: w['jobs']['deploy']['steps'][0]['env'].update(HP93_APPROVED_HEAD='${{ github.sha }}'),
            lambda w: w['jobs']['deploy']['steps'][-1]['env'].update(HP93_APPROVED_HEAD='${{ github.sha }}'),
            lambda w: w['jobs']['deploy']['steps'][-1]['env'].pop('HP95_STAGING_AUTODEPLOY'),
            lambda w: w['jobs']['deploy']['steps'].insert(0, w['jobs']['deploy']['steps'].pop()),
            lambda w: w['jobs']['deploy']['steps'][1]['with'].update(ref='develop'),
            lambda w: w['jobs']['smoke'].update(needs='validation'),
            lambda w: w['jobs']['smoke'].update({'if': 'always()'}),
            lambda w: w['jobs']['smoke'].update({'continue-on-error': True}),
            lambda w: next(s for s in w['jobs']['smoke']['steps'] if 'smoke.py' in s.get('run', ''))['env'].update(EXPECTED_SHA='develop'),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                changed = copy.deepcopy(original)
                mutate(changed)
                with self.assertRaises((AssertionError, KeyError)):
                    verify(changed, validation)

    def test_pr_ci_cannot_acquire_environment_or_secrets(self):
        staging, validation = load('deploy-staging-vps.yml'), load('validate.yml')
        for which in ('pr', 'validation'):
            changed = copy.deepcopy(validation if which == 'validation' else load('frontend-pr-checks.yml'))
            next(iter(changed['jobs'].values()))['environment'] = 'staging-smoke'
            with self.subTest(which=which), self.assertRaises(AssertionError):
                if which == 'validation':
                    verify(staging, changed)
                else:
                    with patch(__name__ + '.load', return_value=changed):
                        verify(staging, validation)
        changed = copy.deepcopy(validation)
        next(s for s in changed['jobs']['validate']['steps'] if 'run' in s)['continue-on-error'] = True
        with self.assertRaises(AssertionError):
            verify(staging, changed)


if __name__ == '__main__':
    unittest.main()
