# HP-95 candidate diagnostics

**Automatic staging remains blocked.** This change prepares PR diagnostics
and tests for future admission. The only live delivery path uses
[HP-93 manual approval](quality-frontend-staging-lock.md). Keep
`HP95_STAGING_AUTODEPLOY` unset. Any nonempty value blocks the manual path.
No value enables automatic delivery.

After human merge, the develop push runs validation. The `activation` job
checks the repository variable before asking for access to an environment.
It has no token permissions, checkout, staging credentials or remote commands.
An empty or stale variable stops this attempt with the exact source SHA and
instructions in the summary. Never approve a different or superseded SHA.
The protected
`staging-smoke` deploy job checks `HP93_APPROVED_HEAD` against the exact
push SHA before checkout or SSH secret binding. The transport repeats the
check against the runner SHA before reading credentials. The shared lock,
recovery barrier and cancellation protocol still apply. The protected
[HP-75 smoke](quality-staging-smoke.md) requires a successful deployment.
Both protected jobs still need their existing approvals. The new check
avoids an approval that would immediately fail before SSH. It cannot
recover or retry a deployment with an unknown outcome.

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

## Rehearsing a single admission record

`scripts/quality/candidate_receipt.py` has no live caller. The offline test
uses the same record builder before and after a simulated merge. Run it with
`python -m unittest discover -s scripts/quality -p 'test_candidate_receipt.py'`.
It creates no check, attestation, environment or deployment.

1. The proposed trusted policy pins the issuer workflow revision P, a
   separate reviewer account ID and a checks-only App ID. No values are
   configured here. Only the operator can select these pins. The candidate
   must never select its own policy or execute in the issuer job.
2. Both CI attempts must identify the same GitHub test merge M, with ordered
   parents B (develop) and H (PR head) and tree T. The record carries the
   repository, PR, run, attempt, job, SARIF upload, analysis and native CodeQL
   check IDs. Version 1 rejects retries and ambiguous results. It requires a
   distinct authenticated GitHub review after those jobs with state
   `APPROVED` on H. Its first line binds the decision to the candidate with
   `HP95-Candidate: sha256:<hex>`, computed over sorted compact JSON before
   adding the review ID and submission time. A copied line cannot replace
   the active review. Existing procedural reviews remain valid only for the
   manual process.
3. The proposed issuer would attest the exact bytes from `prepare` as
   `admission.json` using GitHub build provenance. The trusted caller runs
   from develop at B and would pin the reusable issuer at P. The dedicated
   App would publish one required `delivery/admission` check on M with that
   file's SHA-256 digest as its external ID. No workflow in this PR has
   authority to issue this evidence.
4. `replay` reconstructs the subject from fresh GitHub data on both sides
   of [GitHub CLI verification](https://cli.github.com/manual/gh_attestation_verify).
   It checks the signed human merge C, ordered parents, T, the protected
   develop tip, exact required App and current review. CLI verification
   requires the pinned signer, source B, develop ref, repository, hosted
   runner and predicate. Missing support blocks verification. The tests
   substitute only synthetic GitHub responses and the CLI process. A
   successful rehearsal returns `diagnosticOnly` and grants no rights.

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

Before any cutover, independently verify strict develop checks, the required
App identity, no bypass, native CodeQL merge protection and the staging-only
credential boundary. Exercise a real isolated candidate with an attested
record, then reject stale base/same head, changed tree, skipped or rerun jobs,
forged issuer and revoked review. Prove revocation immediately before delivery.
Until that evidence exists, keep automatic delivery disabled. Do not remove
environment reviewers, configure the switch or deploy from a rehearsal.
