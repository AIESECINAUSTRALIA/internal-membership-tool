# What it costs to run, and what to do about a budget alert

Written for someone with no prior context. How the numbers were worked out:
[`design/gcp-deployment.md`](design/gcp-deployment.md) §11.

> **These are estimates** (2026-11), in Australian dollars. A week after dev is set up,
> replace them with the real numbers from **Billing → Reports** in the Google Cloud console.

**The limit is $500 a year** for all of AIESEC Australia's software dev teams together.

| What | Per month | Notes |
|---|---|---|
| Database server (Cloud SQL) | 13-17 | Charged every hour it exists, used or not. dev and prod share it |
| Its storage and backups | 4-7 | 10 GB, grows by itself. 7 days of backups |
| Backend (Cloud Run) | 0-2 | Switches off when nobody uses it |
| Images (Artifact Registry) | 0-0.50 | Old ones are deleted automatically |
| Passwords (Secret Manager) | 0-0.50 | |
| Website (Firebase Hosting) | 0 | Free up to 10 GB of storage, and 10 GB of traffic a month |
| Web address, certificates, logs | 0 | |
| **Total** | **about 17-27** | **about 205-320 a year**, maybe plus 10% GST |

Adding prod costs little more, because the database server is already shared.

## The alerts

Google emails `gcp-org-admins@aiesecaustralia.org`, which the Tech Lead reads, at 50%, 90% and
100% of two budgets: **$35 a month** and **$500 a year** (`infra/70-budget.sh`). The budgets
cover every project on the billing account, not only this tool.

An alert **doesn't stop anything**. There's no automatic cut-off on purpose: switching off
billing shuts down the database and can delete it.

## What to do when one arrives

1. Open **Billing → Reports**, and group by **Project**, then by **Service**. Is it this tool,
   and which part?
2. Look for the usual causes:

| Going up | Likely cause | Fix |
|---|---|---|
| Cloud Run | `min-instances` above 0, or a bot visiting non-stop | Set it back to 0 in `infra/40-cloud-run.sh` and run it. On dev you can also delete the service: that script and a deploy bring it back |
| Cloud SQL storage | The database grew, or extra backups were made by hand | Delete backups made by hand that are older than 7 days. Storage can't shrink |
| Cloud SQL server | Someone chose a bigger size | Check the size is `db-f1-micro` |
| Artifact Registry | The clean-up rule isn't working | Run `infra/20-artifact-registry.sh` again |

3. 50% halfway through the month is normal. 90% early in the month isn't.

**Never** stop or delete the database server to save money. Prod's data is on it.
