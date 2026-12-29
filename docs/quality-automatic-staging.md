# HP-95 frontend staging after human merge

**Default mode is manual.** Merging this change does not activate automatic
delivery. Keep the existing environment approvals in place. The owner must
separately authorize changes to GitHub settings and the live trial.

## One workflow, one decision

The [staging workflow](../.github/workflows/deploy-staging-vps.yml) validates
a push to protected `develop` first. The repository variable
`HP95_STAGING_AUTODEPLOY` selects exactly one path.

| Value | Before the VPS | Delivery |
| --- | --- | --- |
| Unset or empty | [HP-93](quality-frontend-staging-lock.md) checks the operator's exact `HP93_APPROVED_HEAD` before requesting approval and again before SSH | Existing deploy and HP-75 |
| `verify-native-v1` | Read the actual rule decision, reviews and CI in `hp95-admission` | Deploy and smoke skipped |
| `native-rules-v1` | Same checks plus a fresh decision in the protected transport | Deploy followed by [HP-75](quality-staging-smoke.md) on success |
| Anything else | Stop before environment access | None |

Both native modes reject a simultaneous HP-93 authorization, reruns and debug
runs. Failure never selects the other path. The current environment rules
still apply to every protected job. A successful rehearsal proves no VPS action.

## One-time prerequisites for a separately authorized trial

1. Retain the classic protected branch and its required quality check from
   GitHub Actions for everyone. Inspect all branch rules, bypass actors and
   environment policies with the owner. Block activation if evidence is missing.
2. Use an active repository branch ruleset targeting only `refs/heads/develop`,
   without exclusions or bypasses. Pin its numeric ID in `HP95_RULESET_ID`.
   Require PRs, at least one approval, stale approval dismissal, resolved
   conversations and an up-to-date branch. Require these checks from GitHub
   Actions (integration 15368) and require CodeQL merge protection at **all**
   severities for both alerts and security alerts.

   - `validation / Frontend quality gate`
   - `Deterministic dependency audit`
   - `candidate / Verify CodeQL candidate`

3. Verify that an independent reviewer can actually submit an authenticated
   GitHub `APPROVED` review of the final head after CI and before merge.
   Timestamps tied at either boundary stop admission. Pin that account's
   numeric ID in `HP95_REVIEWER_ID`. It must differ from the PR author and the
   owner. A Codex report in a comment or description remains procedural evidence.
   Without a separate review identity, **keep manual mode**. Do not lock solo
   development behind an approval that nobody can submit.
4. Pin the full reviewed policy commit in `HP95_POLICY_SHA` once. The admission
   job checks out that revision. Only the `src/` and `public/` directories
   may differ from the pin on the base or merge. Git tree IDs cover all other
   paths, including `e2e-staging/`, both Playwright configurations, workflows,
   scripts and any new root files. Changes elsewhere require independent
   review, a manual release and a new pin before resuming native delivery.
   Use repository variables only, with no environment overrides.
5. The existing App's diagnostic check permission alone cannot read
   [rule suites](https://docs.github.com/en/rest/repos/rule-suites).
   The admission job requests only Administration **read** for this one
   repository. Confirm this permission separately with the owner. Isolate
   the App key in `hp95-admission` and the VPS credentials in `staging-smoke`.
   Limit both to trusted workflows on protected develop. Branch filters alone
   cannot isolate workflows. Withhold approval until workflow changes, other
   environment consumers and every release path have equivalent protection.

## Evidence and operator decision

The owner merges the up-to-date PR using GitHub's merge commit method. The
[reader](../scripts/quality/native_admission.py) checks the signed merge,
its parents, the head tree and the candidate tree recorded by both first PR
workflow attempts. It matches the CodeQL analysis to the SARIF upload, the
native CodeQL check to the head and the approval to that same head after CI.
It checks validation and security again on the resulting develop commit.

The isolated App reads the matching rule suite for this push. All active
evaluations must pass, including the three pinned rules. The policy must
predate the merge. A missing or ambiguous record, an untrusted review, a
bypass or a changed branch stops delivery. No new check, attestation, per-PR
text marker or manual SHA is required in native mode.

Only a digest crosses the job boundary. The deploy job requires success of
that same admission job and reconstructs the live evidence using a read-only
job token before reading SSH settings. No App token reaches the transport.
The [shared lock, recovery barrier and pinned SSH protocol](quality-frontend-staging-lock.md)
remain mandatory. The backend writer stays disabled.

Start with a separately approved verification-only push. Record the PR,
head, merge SHA, CI, review, rule decision, successful admission and both
skipped jobs. Confirm negative cases on isolated fixtures. A missing API
permission, missing historical analysis or uncertain rule evaluation blocks
cutover. The owner must review equivalent protection for both environments
before replacing any manual approval. Do not remove reviewers to make a run
pass. Only a separate live trial on a feature merge with deploy and real
HP-75 on that SHA and no additional clicks satisfies HP-95.

## Stop and rollback

Disable the [staging workflow](https://github.com/tracktorist237/hockey-planner/actions/workflows/deploy-staging-vps.yml)
and cancel outstanding runs. The reader and transport recheck workflow state.
Changing variables alone cannot revoke queued runs or stop an active SSH
transaction. Reconcile any uncertain outcome using HP-93 before authorizing
another run. Restore the reviewed manual environment protections, clear the
native switch and any stale one-release authorization, then re-enable the
manual workflow only after operator verification. Roll code back with a
reviewed revert. Never clear a recovery barrier as a shortcut.

## Test the GitHub App separately

The [App connection test](../.github/workflows/hp95-app-canary.yml)
is an optional manual diagnostic. PR checks exercise the workflow with
fake replies. They never receive its environment or key. There is no
push trigger, checkout, reusable caller, VPS access or staging deployment.
Do not make `hp95/app-canary` required. Even a successful run does not
prove `delivery/admission` or authorize a cutover.

After independent review, human merge and verification of the merged
workflow on the protected default branch, the owner can use
[Actions → HP-95 App connection test](https://github.com/tracktorist237/hockey-planner/actions/workflows/hp95-app-canary.yml)
and select **Run workflow** on `develop`. This is a separate operator
decision. There is no SHA input. Use this checklist for the test.

- Verify the exact workflow and commit before approving the job. The only
  permitted environment is `hp95-admission`, restricted to branch `develop`
  with owner review, administrator bypass off and no staging credentials.
  Leave the independent `staging-smoke` protections intact. The test uses
  `deployment: false`, so environment approval still applies without creating
  a GitHub deployment record. Reject unexpected requests for this environment.
- Confirm App 6445250 is installed for `tracktorist237/hockey-planner` only,
  with checks write and metadata read for this probe. Keep `HP95_APP_PRIVATE_KEY` only in
  that environment. No duplicate repository or organization secret, artifact,
  runner file or workflow input should contain this key. Branch restrictions
  alone do not authenticate the requesting workflow.
- The pinned GitHub action mints an installation token for this repo with
  checks write, then attempts to revoke it in its post-step. The numeric
  `app-id` input is supported by this pin but deprecated. Review compatibility
  before upgrading. The scope test checks what the issued token can access.
  It does not audit all installations or the App's entire permission grant.
- Expect a single **neutral** `hp95/app-canary` on the current develop commit,
  with external ID `hp95-canary-<run ID>`. Verify the publisher ID, run, SHA,
  check ID, readback and token revocation. Keep only these public identifiers.
  The probe never authorizes delivery.

Re-runs are rejected. If a request times out, is cancelled or fails during
publication, reconcile the check by SHA, App and external ID before another
dispatch. A branch change during the write may leave a neutral diagnostic
on the original SHA. Do not retry an uncertain write. If the key may be
compromised, suspend the App and have its owner rotate the key. To stop
testing, withhold approval and disable the diagnostic separately. This
changes no deploy lock, recovery barrier, live authorization or backend writer.
