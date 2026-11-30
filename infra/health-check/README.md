# Production health check

`.github/workflows/qotd-health-check.yml` verifies each weekday run and, when a
check or a deploy fails, has Claude investigate and file a private incident
report. Behavior: [production-health-check.feature](../../behaviors/production-health-check.feature).

## What it checks

| Check | When (UTC, weekdays) | Passes when |
| --- | --- | --- |
| `publish` | 19:25 (publication runs 12:00 America/Denver) | Today's scheduled `qotd-publish` execution succeeded, today's Game is published, and its `publication:<day>` Outbound Message is sent |
| `scoring` | 15:20 (morning run starts 07:55 America/Denver) | Today's scheduled `qotd-morning` execution succeeded, the previous weekday's Game is scored, and its Organizer scoring update is sent |

Only executions created by `qotd-scheduler@…` count, so a manual run never
hides a scheduler that did not fire. Weekends pass without inspecting
production. Run a check locally (read-only) with:

```sh
python infra/health-check/check.py publish --day 2026-11-30
```

A failed check, or a failed `Deploy QOTD Cloud Run Jobs` run, starts the
`investigate` job: Claude follows the playbook in the workflow, files one issue
in the private `Hunterb9101/qotd-ops` repository (or comments on an open one),
and opens a **draft** PR here when the fix is a code change. It never merges,
re-runs jobs, sends email, or changes GCP.

## Data handling

This repository and its Actions logs are public. The check selects only
statuses, Game states, and ids, and prints only reasons. The Claude step keeps
`show_full_output` and `display_report` off so tool results stay out of logs
and step summaries. Player email addresses, Submission text, and AI
requests/responses may appear only in `qotd-ops` issues, and only as needed to
show a root cause. See [data handling](../../docs/data-handling.md).

## Setup

Repository secrets (not the `production` environment, so the investigator never
receives production OAuth credentials):

| Secret | Value |
| --- | --- |
| `CLAUDE_CODE_OAUTH_TOKEN` | Created by running `/install-github-app` in Claude Code |
| `QOTD_OPS_TOKEN` | Fine-grained PAT: **Issues** read/write on `qotd-ops`, **Pull requests** read/write on `qotd` |

The existing `GCP_WORKLOAD_IDENTITY_PROVIDER` variable is reused. That provider
only accepts `refs/heads/main`, which scheduled, `workflow_run`, and
`workflow_dispatch`-on-main events satisfy.

`qotd-verifier` is read-only. BigQuery data access is scoped to the `qotd`
dataset; the investigator can run queries but cannot write tables.

| Role | Scope |
| --- | --- |
| `roles/run.viewer` | project |
| `roles/logging.viewer` | project |
| `roles/monitoring.viewer` | project |
| `roles/cloudscheduler.viewer` | project |
| `roles/bigquery.jobUser` | project (run read queries) |
| `roles/bigquery.resourceViewer` | project (`INFORMATION_SCHEMA.JOBS` and failed jobs' parameters, which hold the masked provider errors) |
| `roles/bigquery.dataViewer` | dataset `qotd` only |
| `roles/iam.workloadIdentityUser` | on the service account, for this repository's GitHub principal set |

```sh
P=question-of-the-day-501919
V=qotd-verifier@$P.iam.gserviceaccount.com
gcloud iam service-accounts create qotd-verifier --project=$P \
  --display-name="QOTD health check (read-only)"
for role in roles/run.viewer roles/logging.viewer roles/monitoring.viewer \
  roles/cloudscheduler.viewer roles/bigquery.jobUser roles/bigquery.resourceViewer; do
  gcloud projects add-iam-policy-binding $P --condition=None \
    --member=serviceAccount:$V --role=$role
done
bq add-iam-policy-binding --member=serviceAccount:$V \
  --role=roles/bigquery.dataViewer "$P:qotd"
gcloud iam service-accounts add-iam-policy-binding $V --project=$P \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/422561334316/locations/global/workloadIdentityPools/github/attribute.repository/Hunterb9101/qotd"
```

A new service account can take a minute to propagate; rerun a binding that
reports it does not exist.
