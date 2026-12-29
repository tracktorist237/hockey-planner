# HP-95 F1: public GitHub provenance metadata

`hp95-pr-provenance.json` is an allowlisted projection of real REST responses,
captured read-only on 2026-11-28. It contains public IDs, SHAs, refs, workflow/job
states/times and PR associations; no credentials, PR body, user records, author
email, source payloads or logs. Values were not rewritten to manufacture an approval.

Sources under `https://api.github.com/repos/tracktorist237/hockey-planner/`:

* `pulls/26`
* `actions/runs/45903910710`, `actions/runs/45903910628`
* `actions/runs/45903017610`, `actions/runs/41657592745`
* `actions/runs/45903910710/attempts/1/jobs`
* `actions/runs/45903910628/attempts/1/jobs`
* `check-runs/140196441507`

The quality/security runs and native CodeQL result match PR #26's captured
ID/number, head/base SHA/ref and repository IDs. Tests mutate copies only to
exercise stale-base, wrong-PR, missing, malformed and ambiguous evidence, including
newer invalid evidence alongside an older valid success. Matching metadata is not
post-merge authorization.

Crucially, the older run's immutable `head_sha` is `f088d3e...`, but its
`pull_requests[0].head.sha` follows the current PR head `d40b4c7...`. GET run and
attempt endpoints show this live association, not an immutable event snapshot.
The observed merged PR #23 run has an empty `pull_requests` array. Do not infer
that all GitHub runs behave identically, or accept an empty association as proof.

Quality exposes a referenced reusable-workflow SHA; this security run exposes no
equivalent immutable snapshot, and the native check association does not attest
the historical comparison base. Thus exact association matching is necessary but
insufficient. Production `verify` remains explicitly BLOCKED, even when every
metadata comparison succeeds. A separately reviewed immutable provenance design is
required before activation; no status/time/current-PR fallback or new approval
mechanism is introduced by this fixture or correction.

## PR #30 after human merge, 2026-12-27

`hp95-pr30-merge.json` contains only the fields needed to compare the PR quality
attempt with the final commit. Sources in the same repository are `pulls/30`,
`actions/runs/52142041081/attempts/1`, `actions/runs/52142041093`, the native
check 161233375144 from the head's check runs, and the two `commits/{sha}`
responses for the tested and published merges. All three PR associations were
empty at capture. Validation's local reusable workflow identified a distinct
test merge with the same ordered parents and Git tree as the published merge.
The security run had no referenced workflows. No field was invented to turn
this historical case into a delivery authorization.

## Job freshness, 2026-12-27

The original quality and security projections above were extended with
`run_started_at` and job `run_attempt` from the corresponding attempt 1 and
jobs endpoints after matching their original fields. `hp95-partial-rerun.json`
projects `actions/runs/52143483529/attempts/{1,2}` and their `/jobs` results
for the validation job only. Attempt 2 shows a different job ID and the new
attempt number but copies both times from attempt 1. This is a negative case
for automatic admission. It does not change manual HP-93 deployment policy.
