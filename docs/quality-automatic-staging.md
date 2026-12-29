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
| Any other value | Stop before any environment request |

The two opt-in modes reject a simultaneous manual authorization, reruns,
debug runs and missing report references. There is no automatic fallback.
Existing environment approvals remain effective. **Do not activate live
mode with the current manual prompts or remove reviewers just to pass.**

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

## Stop and rollback

Disable the [workflow](https://github.com/tracktorist237/hockey-planner/actions/workflows/deploy-staging-vps.yml)
and cancel outstanding runs. The reader and transport recheck workflow state.
A variable change alone cannot stop queued runs or active SSH. Reconcile any
uncertain result using HP-93. Restore the reviewed manual environment controls,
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
