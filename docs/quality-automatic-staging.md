# HP-95 frontend staging after owner merge

The owner checks the linked independent review and clicks **Merge** with the
default merge message. The [workflow](../.github/workflows/deploy-staging-vps.yml)
validates the resulting develop commit, verifies the decision, deploys to
staging and runs [HP-75](quality-staging-smoke.md). This is the target for
eligible features **after** a separate, one-time owner activation.

## What runs today

| Repository variable `HP95_STAGING_AUTODEPLOY` | Effect |
| --- | --- |
| Empty or unset | [Manual HP-93](quality-frontend-staging-lock.md) stays in force with the exact `HP93_APPROVED_HEAD` |
| `verify-owner-merge-v1` | Verify a real prepared merge and applied rules, skip deploy and smoke |
| `owner-merge-v1` | Require that decision and recheck it before SSH, then deploy and smoke |
| `verify-locked-v1` | Bind the protected push to a locked controller, verify the decision and applied rules, skip deploy and smoke |
| `locked-v1` | Same controller and proof, rechecked before staging SSH, then require real HP-75 |
| Any other value | Stop before any environment request |

All opt-in modes reject a simultaneous manual authorization, reruns,
debug runs and missing report references. There is no automatic fallback.
Merging a workflow change does not change settings or authorize a release.
The original modes require the manual environment protections on develop.
The locked modes require the separate cutover below. Never grant unreviewed
workflows on develop automatic access to either environment.

## Coordinator handoff for an eligible feature

1. Only changes inside `src/` and `public/` qualify. The approved policy, PR
   base and resulting develop merge must match everywhere else. This covers
   both Playwright configurations, HP-75, lockfiles, scripts and workflows.
   A policy change needs separate review, a manual release and a new pin.
2. On the up-to-date Draft PR, verify first-attempt quality and security CI.
   Both runs must reference the same test merge. The head and test merge must
   have the same tree. Obtain an independent, read-only Codex review of this
   exact diff. Stop on any finding that needs a fix or any uncertain outcome.
3. Only on a real APPROVE, the coordinator posts the following as a PR
   conversation comment using the owner's Codex connection. Replace the
   placeholders with the actual values. Use full commit IDs. Include the
   separate reviewer session and sanitized findings in the body.

```text
HP95/v1 #<PR number> <head> APPROVE
Base <base> Candidate <test merge>
Author <implementation session> Reviewer <independent session>

<Independent review report and verification links>
```

4. Read the posted comment back from GitHub. From the trusted policy checkout
   pass its JSON with `id` and `body` on standard input to
   `python3 -B scripts/quality/native_admission.py --title-suffix`. Append a
   space and the output to the PR title through the connector. Link the
   comment in the description. The coordinator handles this, without asking
   the owner to copy a SHA, calculate a digest or change the merge message.
   Recheck the head, base, test merge, title, green checks and conversations
   before handing off. Any new commit requires new CI and fresh review.
5. The owner checks the actual linked report and merges in GitHub. Keep the
   default GitHub merge-commit format with the PR title in the message.
   No squash, rebase, automatic merge or edited message. Withhold the merge
   if review independence or the content of the decision is in doubt.

## Trust boundary

The [reader](../scripts/quality/native_admission.py) requires the canonical
owner, a verified web-flow merge, the exact parents and tree, and the report
ID and SHA-256 digest in the signed merge message. It reads the unique unedited
report from this PR, checks GitHub's attribution to the owner's Codex connector
(App 1144995) and verifies strict ordering of CI, report and merge. Deletion,
editing, conflicting reports, stale candidates and unresolved formal review
objections block delivery. To withdraw a report, edit that exact report or
post a second decision with the same version, PR and head prefix.

The signed owner merge is the release decision. GitHub authenticates the
publishing channel, but cannot prove from session names that a different
agent conducted review. That is a procedural check by the coordinator and
the owner. If this trust boundary is unacceptable, keep HP-93. Never count
the report as a native GitHub approval. Where formal approvals are required,
the reader also checks fresh approvals by distinct non-author accounts.

## One-time prerequisites for a separately authorized trial

- Preserve the classic develop quality gate for everyone. Inspect all branch
  rules and bypass actors. Pin the ID of an active repository ruleset targeting
  only `refs/heads/develop` without exclusions or bypasses in `HP95_RULESET_ID`.
  Require PRs, resolved conversations, strict up-to-date status checks from
  GitHub Actions (15368) for `validation / Frontend quality gate`,
  `Deterministic dependency audit` and `candidate / Verify CodeQL candidate`.
  Require CodeQL merge protection at all alert and security severities.
  Preserve any formal approvals and require stale dismissal where applicable.
- Set `HP95_POLICY_SHA` to the full independently reviewed policy revision
  once. Keep these pins and the mode at repository scope without environment
  overrides. The isolated admission job checks out that revision. It uses
  App 6445250 only to read [applied rule suites](https://docs.github.com/en/rest/repos/rule-suites)
  for this repository. The diagnostic checks grant does not cover this.
  The pinned token action requests Administration **read**. Confirm that
  permission with the owner before any trial. Never give the App VPS access.
- Keep the App key in `hp95-admission` and the VPS credentials in
  `staging-smoke`. Both must be restricted to trusted develop workflows.
  Branch filters alone cannot isolate workflows. Before replacing manual
  approval, require an independently reviewed equivalent environment control
  that denies every other workflow and untrusted revision. If unavailable,
  retain the reviewers and keep live mode off. New workflow code cannot
  change or approve GitHub environments.
- First authorize a verification-only trial. Require actual rule passes for
  the owner push, matching PR and CodeQL results, successful develop validation
  and security, a verified report, skipped deploy and skipped smoke. Rehearse
  negative cases on fixtures. Authorize live operation separately only after
  proving the protection boundary. A real feature merge with automatic
  delivery and matching HP-75 without further clicks is the acceptance test.

The protected transport accepts only the digest from the successful admission
job of this run and reconstructs current evidence before reading SSH settings.
The App token never reaches the transport. Keep the [shared lock, recovery
barrier and host pin](quality-frontend-staging-lock.md). The backend writer
stays disabled.

## Replacing the two environment prompts

The [controller](../.github/workflows/hp95-controller.yml) runs only the reviewed
policy on a frozen branch. The release source is still the protected develop
push. The owner uses **Merge** once per eligible feature. Neither workflow
can review deployments, modify GitHub settings or impersonate the owner.

1. The original develop workflow runs validation and checks the owner push.
   One job with Actions write and no checkout or environment dispatches the
   fixed controller file on `hp95-<HP95_POLICY_SHA>` once. The
   [dispatch API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)
   returns its run ID. A separate read-only waiting job binds this ID to the
   original push's before SHA and mode in its GitHub job name. The parent
   holds the existing concurrency group until the controller finishes.
2. The [guard](../scripts/quality/locked_staging.py) treats both dispatch
   inputs as untrusted. It requires the GitHub Actions bot, the locked ref,
   both workflow identities, first attempts, the exact active waiting job
   and the same reviewed controls on the parent and source. It checks the
   signed owner merge, candidate, independent review, required CI, security,
   rules and current tip without an environment. A direct dispatch, rerun,
   stale push or missing response cannot provide this binding.
3. Only the admission job receives the App key. It checks the applied rule
   suite, recomputes the evidence and returns the matching digest. Only live
   mode allows the transport to verify this decision again and send the
   pinned HP-93 supervisor. The source argument must match the admitted
   develop SHA. Only that SHA may pass real staging smoke. No dispatch input
   selects executable code. The controller's GitHub ref identifies policy,
   so record the **parent's develop SHA** and the child run link as evidence.
4. The parent requires the exact four child jobs and their conclusions.
   Verification mode requires both deployment jobs skipped. Live mode
   requires all four successful. A missing result or an uncertain SSH
   outcome requires operator reconciliation. Never retry deployment blindly.

### One-time operator cutover after review and human merge

The workflow has no settings writer. Obtain separate owner authorization for
the frontend settings change. Keep the existing reviewers until all checks
below for the replacement control have passed. Stop if anything is unknown.

1. Confirm the reviewed HEAD, matching merge tree, green PR and develop
   validation and security. A change to this policy itself cannot qualify
   for automatic release. Verify that no deployment is active, pending or
   uncertain. Disable the parent while changing settings. Keep the original
   develop rules unchanged and the backend writer disabled.
2. Create a fresh branch named `hp95-<40 lowercase hex digits of reviewed HEAD>`
   at that exact commit. Verify it was never used by another run, has no
   conflicting tag and has exactly that SHA. In
   [Rulesets](https://github.com/tracktorist237/hockey-planner/settings/rules)
   protect **only** this branch with one active repository ruleset, no
   exclusions or bypass actors. Restrict creations, updates and deletions.
   Disallow upstream sync. Verify the effective rules and branch tip again.
   A read-only API may omit bypass lists. Verify these as administrator.
3. Inspect **all workflows at that pin**, including reusable callers. Only
   the controller may reach either environment from this branch. The old
   deploy workflow is develop-push-only. The App probe must fail its develop
   ref check before its environment. Verify no queued or historical runs
   can use another workflow at this ref. Do not reuse branches for upgrades.
4. With owner review still enforced, replace the branch filter for
   [hp95-admission](https://github.com/tracktorist237/hockey-planner/settings/environments/32497778120/edit)
   and [staging-smoke](https://github.com/tracktorist237/hockey-planner/settings/environments/23056228546/edit)
   with exactly the locked **branch**. No tags, wildcards, develop, bypass
   or environment variable overrides. Preserve secret separation (below). Verify
   both saved filters, the branch lock and the reviewed workflow inventory
   before replacing the reviewer requirement. Never allow all branches.
5. In [Actions variables](https://github.com/tracktorist237/hockey-planner/settings/variables/actions)
   pin that HEAD in `HP95_POLICY_SHA`, keep the verified develop ruleset ID,
   leave `HP93_APPROVED_HEAD` unset and select `verify-locked-v1`. Once the
   equivalent boundary is verified and approved, remove only the redundant
   reviewer requirement on the two locked environments. Keep administrator
   bypass disabled. Recheck both filters and the rules. Re-enable the parent.
   This also blocks the old manual routes and optional App probe.
6. Require a real eligible owner merge, automatic guard and admission, both
   deployment jobs skipped and no approval prompt. After separate live
   authorization switch to `locked-v1`. Require another eligible feature
   merge with automatic deployment and successful HP-75 before closing HP-95.
   A new policy revision requires fresh review and a new locked branch.

### Credential boundary for the locked controller

Before removing reviewers, verify secret **names and scopes** with the
administrator. The App key belongs only to `hp95-admission`. The diagnostic
pair and `STAGING_KNOWN_HOSTS` belong only to `staging-smoke`. Stop on any
repository or organization alias for environment secrets. Never expose values.

Before live mode, require `HP95_STAGING_VPS_HOST`, `HP95_STAGING_VPS_USER`
and `HP95_STAGING_VPS_SSH_KEY` **only** in `staging-smoke`. Preserve the
reviewed host pin, HP-93 deployment account, shared lock and recovery
protocol. Require a dedicated staging credential with no production access.
Verify-only mode needs no SSH credentials. If the prerequisites are missing,
stay in verification mode and obtain separate operator authorization for
provisioning. Do not copy or reuse production credentials.

The legacy and production workflows reference the same repository names.
[GitHub secret precedence](https://docs.github.com/en/actions/reference/security/secrets#naming-your-secrets)
allows a missing environment entry to resolve to a repository secret. The
controller uses distinct names and rejects missing values before SSH.
This change neither migrates credentials nor reduces the scope of existing
repository secrets. That remains an independent administrative risk.

## Stop and rollback

Disable the [parent](https://github.com/tracktorist237/hockey-planner/actions/workflows/deploy-staging-vps.yml)
and [controller](https://github.com/tracktorist237/hockey-planner/actions/workflows/hp95-controller.yml)
and cancel outstanding runs in both. The reader and transport recheck workflow state.
A variable change alone cannot stop queued runs or active SSH. Reconcile any
uncertain result using HP-93. Restore owner review on **both** environments
and verify it before restoring develop-only branch access. Retain the lock,
clear the switch and stale authorizations, then re-enable the manual workflow
only after verification. Revert code through a reviewed PR. Never clear a
recovery barrier as a shortcut.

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
