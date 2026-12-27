# HP-95 candidate diagnostics

**Automatic staging remains blocked.** This change prepares PR diagnostics
and tests for future admission. The only live delivery path uses
[HP-93 manual approval](quality-frontend-staging-lock.md). Keep
`HP95_STAGING_AUTODEPLOY` unset. Any nonempty value blocks the manual path.
No value enables automatic delivery.

After human merge, the develop push runs validation. The protected
`staging-smoke` deploy job checks `HP93_APPROVED_HEAD` against the exact
push SHA before checkout or SSH secret binding. The transport repeats the
check against the runner SHA before reading credentials. The shared lock,
recovery barrier and cancellation protocol still apply. The protected
[HP-75 smoke](quality-staging-smoke.md) requires a successful deployment.
This PR does not change approvals or provide an alternative recovery route.

## What the PR checks establish

On same-repository PRs to develop, the security workflow passes the analyze step's
SARIF upload ID to a separate read-only job after both security jobs succeed. The
job checks processing and retrieves the analysis by that ID, requiring a single
error-free CodeQL row for this candidate, PR ref, category and analysis key.
It prints only diagnostic IDs and SHAs. It receives no staging secrets or write
permissions. The deploy workflow never consumes the log as proof of approval.

## What the offline admission tests establish

The deploy workflow and SSH transport do not call the automatic verifier.
Tests exercise its metadata checks independently of the final denial.

The verifier requires both selected PR workflow attempts to reference the same
test merge on `refs/pull/<number>/merge`. It checks the complete local workflow
path and SHA for `validate.yml` and `pr-candidate.yml` respectively. It reads the
test commit by SHA, checks its ordered parents against the PR base and head and
compares its Git tree with the actual develop merge. The commit IDs may differ.
PR #30 is a recorded example. Its earlier security run lacks this reference and
all three post-merge associations were empty. It is ineligible for automatic replay.

For each required job, the verifier checks attempt number, SHA and execution
interval. On reruns the attempt endpoint must confirm the new start time.
A copied success may have a new job ID and attempt number but retain its
original timestamps. Jobs that predate a retry or start on an ambiguous
same-second retry boundary are rejected. The
[recorded partial rerun](../scripts/quality/fixtures/github/README.md)
covers this case. Manual HP-93 rerun policy is unchanged.

## F1 remains open for automation

Current REST associations can follow a changed PR or disappear after merge.
Matching trees and a processed upload do not authenticate the native CodeQL
alert verdict for that candidate. A PR comment or description cannot
authenticate an independent review either. Keep `UnprovenPRBase` in place.
No caller may treat metadata, a log, a switch or a PR-controlled result as
an admission record.

Automatic delivery requires a separately reviewed trusted issuer binding
both decisions to the exact candidate, end-to-end negative tests for stale
or forged evidence, reruns, skipped checks, revoked reviews and changed
trees, and separate owner authorization for any cutover. Keep credentials
isolated and all existing protections in force.
