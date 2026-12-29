"""Exercise the actual manual workflow with a synthetic environment and HTTPS replies."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

import yaml


WORKFLOWS = Path(__file__).resolve().parents[2] / '.github/workflows'
FILE = WORKFLOWS / 'hp95-app-canary.yml'
REPO = 'tracktorist237/hockey-planner'
SHA = 'a' * 40
SLUG = 'hp-admission-1146646574'
CONTEXT = dict(GITHUB_REPOSITORY=REPO, GITHUB_REPOSITORY_ID='1146646574',
               GITHUB_REPOSITORY_OWNER_ID='74918383', GITHUB_ACTOR_ID='74918383',
               GITHUB_TRIGGERING_ACTOR='tracktorist237', GITHUB_EVENT_NAME='workflow_dispatch',
               GITHUB_RUN_ATTEMPT='1', GITHUB_RUN_ID='802', GITHUB_REF='refs/heads/develop',
               GITHUB_REF_PROTECTED='true', GITHUB_SHA=SHA, GITHUB_WORKFLOW_SHA=SHA,
               GITHUB_WORKFLOW_REF=f'{REPO}/.github/workflows/{FILE.name}@refs/heads/develop')
BRANCH = {'name': 'develop', 'protected': True, 'commit': {'sha': SHA}}
REPOSITORY = {'id': 1146646574, 'full_name': REPO}
CHECK = {'id': 44, 'name': 'hp95/app-canary', 'head_sha': SHA, 'status': 'completed',
         'conclusion': 'neutral', 'external_id': 'hp95-canary-802',
         'app': {'id': 6445250, 'slug': SLUG}}


class AppCanaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = yaml.safe_load(FILE.read_text(encoding='utf-8'))
        cls.scope = cls.workflow['jobs']['scope']['steps'][0]
        cls.tip, cls.mint, cls.probe = cls.workflow['jobs']['probe']['steps']

    def test_only_manual_and_approved_jobs_can_reach_the_app(self):
        workflow = self.workflow
        self.assertEqual(set(workflow), {'name', True, 'permissions', 'concurrency', 'jobs'})
        self.assertEqual(workflow[True], {'workflow_dispatch': None})
        self.assertEqual(workflow['permissions'], {})
        self.assertEqual(workflow['concurrency'], {'group': 'hp95-app-canary', 'cancel-in-progress': False})
        self.assertEqual(set(workflow['jobs']), {'scope', 'probe'})
        scope, probe = workflow['jobs']['scope'], workflow['jobs']['probe']
        self.assertEqual(scope, {'runs-on': 'ubuntu-latest', 'timeout-minutes': 2, 'steps': [self.scope]})
        self.assertEqual(set(probe), {'needs', 'runs-on', 'timeout-minutes', 'environment', 'permissions', 'steps'})
        self.assertEqual(probe['needs'], 'scope')
        self.assertEqual(probe['runs-on'], 'ubuntu-latest')
        self.assertEqual(probe['timeout-minutes'], 5)
        self.assertEqual(probe['permissions'], {'contents': 'read'})
        self.assertEqual(probe['environment'], {'name': 'hp95-admission', 'deployment': False})
        for step in (self.scope, self.tip, self.probe):
            self.assertEqual(set(step), {'run', 'name', 'shell'} | (set() if step is self.scope else {'env'}))
            self.assertNotIn('${{', step['run'])
            self.assertEqual(step['shell'], 'python3 -I -B {0}' if step is self.probe else 'bash')
        self.assertEqual(self.tip['env'], {'GH_TOKEN': '${{ github.token }}'})
        self.assertEqual(self.probe['env'], {'APP_TOKEN': '${{ steps.app.outputs.token }}',
                                             'APP_SLUG': '${{ steps.app.outputs.app-slug }}',
                                             'REF_TOKEN': '${{ github.token }}'})

    def test_key_only_reaches_pinned_action_for_one_repo_with_token_revocation(self):
        self.assertEqual(set(self.mint), {'name', 'id', 'uses', 'with'})
        self.assertEqual(self.mint['id'], 'app')
        self.assertEqual(self.mint['uses'], 'actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e')
        self.assertEqual(self.mint['with'], {
            'app-id': '6445250', 'private-key': '${{ secrets.HP95_APP_PRIVATE_KEY }}',
            'owner': 'tracktorist237', 'repositories': 'hockey-planner', 'permission-checks': 'write'})
        self.assertEqual(str(self.workflow).count('secrets.'), 1)
        for value in ('staging-smoke', 'VPS_', 'delivery/admission', 'actions/checkout', 'id-token'):
            self.assertNotIn(value, str(self.workflow))
        for path in WORKFLOWS.iterdir():
            if path != FILE and path.suffix in ('.yml', '.yaml'):
                raw = path.read_text(encoding='utf-8')
                self.assertNotIn(FILE.name, raw.lower(), path)
                if path.name in ('deploy-staging-vps.yml', 'hp95-controller.yml'):
                    # The two mutually exclusive admission paths can only read
                    # rules. Neither inherits the canary's checks write scope.
                    workflow = yaml.safe_load(raw)
                    if path.name == 'deploy-staging-vps.yml':
                        self.assertEqual(workflow[True], {'push': {'branches': ['develop']}})
                    else:
                        self.assertEqual(set(workflow[True]), {'workflow_dispatch'})
                        self.assertEqual(workflow['jobs']['admission']['needs'], 'guard')
                    reader = workflow['jobs']['admission']
                    self.assertEqual(reader['environment'], {'name': 'hp95-admission', 'deployment': False})
                    expected = dict(self.mint['with'])
                    del expected['permission-checks']
                    expected['permission-administration'] = 'read'
                    self.assertEqual(reader['steps'][1]['uses'], self.mint['uses'])
                    self.assertEqual(reader['steps'][1]['with'], expected)
                    self.assertEqual(raw.lower().count('hp95_app_private_key'), 1)
                    self.assertEqual(raw.lower().count('hp95-admission'), 1)
                    self.assertEqual(str(reader).count('secrets.'), 1)
                else:
                    for value in ('hp95-admission', 'hp95_app_private_key'):
                        self.assertNotIn(value, raw.lower(), path)

    @staticmethod
    def shell(script, **env):
        return subprocess.run(['bash', '--noprofile', '--norc', '-c', script],
                              env={'PATH': os.environ['PATH'], **CONTEXT, **env},
                              capture_output=True, timeout=10).returncode

    def test_dispatch_bound_to_owner_workflow_protected_ref_and_first_attempt(self):
        command = self.scope['run']
        self.assertEqual(self.shell(command), 0)
        for key, value in (('EVENT_NAME', 'pull_request'), ('EVENT_NAME', 'push'),
                           ('REF', 'refs/tags/develop'), ('REF', 'refs/heads/master'),
                           ('REF_PROTECTED', 'false'), ('REPOSITORY', 'other/hockey-planner'),
                           ('REPOSITORY_ID', '1'), ('REPOSITORY_OWNER_ID', '1'), ('ACTOR_ID', '1'),
                           ('TRIGGERING_ACTOR', 'other'), ('WORKFLOW_REF', REPO + '/other'),
                           ('WORKFLOW_SHA', 'b' * 40), ('RUN_ATTEMPT', '2')):
            with self.subTest(key=key, value=value):
                self.assertNotEqual(self.shell(command, **{'GITHUB_' + key: value}), 0)
        for sha in ('', '0' * 40, 'a' * 7, 'a' * 40 + '\n'):
            self.assertNotEqual(self.shell(command, GITHUB_SHA=sha, GITHUB_WORKFLOW_SHA=sha), 0)
        self.assertNotEqual(self.shell(command, RUNNER_DEBUG='1'), 0)

    def test_recheck_before_mint_rejects_stale_tip_and_partial_rerun(self):
        command = """gh() {
            test "$*" = "api --hostname github.com repos/tracktorist237/hockey-planner/branches/develop" || return 1
            echo "$BRANCH"
        }
        """ + self.tip['run']
        self.assertEqual(self.shell(command, BRANCH=json.dumps(BRANCH)), 0)
        self.assertNotEqual(self.shell(command, BRANCH=json.dumps(BRANCH), GITHUB_RUN_ATTEMPT='2'), 0)
        for row in ({}, dict(BRANCH, name='master'), dict(BRANCH, protected=False),
                    dict(BRANCH, commit={'sha': 'b' * 40})):
            self.assertNotEqual(self.shell(command, BRANCH=json.dumps(row)), 0)

    def execute(self, changes=None, *, valid=False, **env):
        rows = [(200, {'total_count': 1, 'repositories': [REPOSITORY]}),
                (200, BRANCH), (201, CHECK), (200, CHECK), (200, BRANCH)]
        for index, value in (changes or {}).items():
            rows[index] = value
        values = {**CONTEXT, 'APP_TOKEN': 'fake-app', 'REF_TOKEN': 'fake-reader', 'APP_SLUG': SLUG, **env}
        output = StringIO()
        requests = []

        def connect(host, timeout):
            status, data = rows[len(requests)]
            connection = Mock()
            connection.request.side_effect = lambda method, path, body, headers: requests.append(
                (host, timeout, method, path, body, headers['Authorization']))
            response = connection.getresponse.return_value
            response.status = status
            if isinstance(data, Exception):
                response.read.side_effect = data
            else:
                response.read.return_value = json.dumps(data).encode()
            return connection

        with patch.dict(os.environ, values, clear=True), patch('http.client.HTTPSConnection', connect), \
                redirect_stdout(output), redirect_stderr(output):
            if valid:
                exec(self.probe['run'], {})
            else:
                with self.assertRaises(SystemExit) as failure:
                    exec(self.probe['run'], {})
                self.assertTrue(str(failure.exception).startswith('HP-95 canary failed'))
                self.assertNotIn('fake-', str(failure.exception))
                self.assertEqual(output.getvalue(), '')
        self.assertNotIn('fake-', output.getvalue())
        self.assertLessEqual(sum(r[2] == 'POST' for r in requests), 1)
        return requests, output.getvalue()

    def test_publishes_neutral_once_then_verifies_same_check_and_tip(self):
        calls, log = self.execute(valid=True)
        base = '/repos/' + REPO
        branch = base + '/branches/develop'
        checks = base + '/check-runs'
        self.assertEqual([(c[2], c[3]) for c in calls], [
            ('GET', '/installation/repositories?per_page=2'), ('GET', branch),
            ('POST', checks), ('GET', checks + '/44'), ('GET', branch)])
        for host, timeout, method, path, body, auth in calls:
            self.assertEqual((host, timeout), ('api.github.com', 15))
            self.assertEqual(auth, 'Bearer fake-reader' if path == branch else 'Bearer fake-app')
            if method == 'POST':
                data = json.loads(body)
                self.assertIn('Diagnostic only', data.pop('output')['summary'])
                self.assertEqual(data, {k: v for k, v in CHECK.items() if k not in ('id', 'app')})
            else:
                self.assertIsNone(body)
        self.assertIn('App 6445250, neutral check 44, develop ' + SHA, log)

    def test_mismatch_before_publication_never_writes(self):
        for env in ({'APP_TOKEN': ''}, {'APP_SLUG': 'other'}, {'REF_TOKEN': ''}, {'GITHUB_RUN_ID': 'abc'}):
            self.assertFalse(any(c[2] == 'POST' for c in self.execute(**env)[0]))
        for repos in ([], [REPOSITORY, REPOSITORY], [dict(REPOSITORY, id=1)], [dict(REPOSITORY, full_name='other')]):
            calls, _ = self.execute({0: (200, {'total_count': 1, 'repositories': repos})})
            self.assertEqual(len(calls), 1)
        for row in ({}, dict(BRANCH, protected=False), dict(BRANCH, commit={'sha': 'b' * 40})):
            self.assertEqual(len(self.execute({1: (200, row)})[0]), 2)

    def test_no_retry_of_uncertain_writes_or_untrusted_responses(self):
        for i in range(5):
            for failure in ((302, {}), (503, {'error': 'fake-response'}), (200 if i != 2 else 201, OSError('fake-error'))):
                with self.subTest(index=i, status=failure[0]):
                    self.assertEqual(len(self.execute({i: failure})[0]), i + 1)
        self.execute({2: (201, dict(CHECK, id='../other'))})
        self.execute({4: (200, dict(BRANCH, commit={'sha': 'b' * 40}))})

    def test_rejects_wrong_publisher_conclusion_or_check_identity(self):
        for index, status in ((2, 201), (3, 200)):
            for field, value in (('id', 48), ('name', 'delivery/admission'), ('status', 'queued'),
                                 ('external_id', 'other'), ('head_sha', 'b' * 40), ('conclusion', 'success'),
                                 ('app', {'id': 15368, 'slug': SLUG}), ('app', {'id': 6445250, 'slug': 'other'})):
                with self.subTest(index=index, field=field):
                    self.execute({index: (status, {**CHECK, field: value})})
