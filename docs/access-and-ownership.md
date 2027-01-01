# Access and ownership

Who owns what, how people get access, and what to do when someone leaves.

Written for the person who takes over next year with no prior context. AIESEC Australia's
leadership and dev team change roughly every year, so access is tied to **positions**,
never to named people. If you find something that only works because one specific person
has access, check §4 covers how to recover it.

**Status:** started in DEV-78 (2026-12-01), owners confirmed 2026-12-07. Rows marked
_[to confirm]_ still need checking.

**Roles used in this doc:**

- **Tech Lead** = the dev team lead. Holds `hello@` (§3).
- **Pro bono software engineer**: a volunteer engineer who supports the dev team across
  terms. In 2026 the same person is both Tech Lead and pro bono software engineer. They are
  listed separately because they may be different people in later years.
- **MC**: the national leadership team, e.g. MCP (president), MCVP Finance.

---

## 1. Owners table

Every account is owned by AIESEC Australia as an organisation, never by a personal account.

| What | What it's for | Owned by (role) | How access is held | Credentials live in |
|---|---|---|---|---|
| **Google Workspace** (`aiesecaustralia.org`) | the domain's accounts and groups | Workspace super admin: the Tech Lead / pro bono software engineer, plus the other holders of the super admin account (see below) | super admin role in admin.google.com | that person's account |
| **`hello@aiesecaustralia.org`** | the operator account for Google Cloud (§3) | **Tech Lead** (dev team lead) only | the login itself | Bitwarden item that only the Tech Lead can open; recovery through the super admin (§4) |
| **Google Cloud organization** (`954556687489`) | hosting for the membership tool (and future dev team projects) | Tech Lead, through `hello@` | `hello@` is in `gcp-org-admins@` (§2) | — |
| **Billing account** `AIESECAustralia` (`015407-260BFC-0EBF39`, AUD) | pays for all dev teams' Google Cloud projects | Tech Lead through `hello@` (Billing Account Administrator); card held by MC VP Finance | `gcp-org-admins@`, at org level | the card: MC VP Finance |
| **GitHub organisation** | code, CI, deploys | org owners: one MC member (MCP or an MCVP), the Tech Lead, and the pro bono software engineer | GitHub Teams `tech-leads` (admin), `developers` (write) | members' own GitHub accounts |
| **EXPA developer account** | the OAuth app for "Sign in with EXPA" (one production app, for dev and prod) | MC (shared account, never a personal one) | shared login | Bitwarden |
| **Cloudflare** | DNS for `aiesecaustralia.org` (owned by the national team). This tool only adds records for `members.aiesecaustralia.org` and `members-dev.aiesecaustralia.org` | members with DNS edit: one MC member, the Tech Lead, and the pro bono software engineer | Cloudflare account members | members' own accounts |
| **Squarespace Domains** | registration of `aiesecaustralia.org` | **MCVP Finance** (also the card holder) | the Squarespace account's email is `hello@`, so its sign-in and password-reset emails arrive there | the login: `hello@`'s mailbox, read as in §3 |
| **Bitwarden** | shared passwords (EXPA developer account...) and the Tech Lead's `hello@` item | MC + Tech Lead | collections by role | members' own Bitwarden accounts |

**Domain:** `aiesecaustralia.org` expires **2027-10-23**. Auto-renew is on and charged to
the MCVP Finance's card. If that card expires or MCVP Finance changes, the domain stops
renewing, and the website, email and this tool all go down with it. A calendar reminder on
`hello@`'s calendar for **2027-08-24** (60 days before) says to check the card on file still
works (confirmed 2026-12-07). At each renewal, add next year's reminder.

**Workspace super admins:** there should be at least 2. A super admin can reset `hello@` and
can always regain control of Google Cloud, so they are the recovery path for everything in
this doc (§4).

**Who holds super admin (2026-12-07):** the Tech Lead, and other people who also hold the
super admin account. So if the Tech Lead is unavailable, someone else can still reset
`hello@` (§4). At every handover, check that at least one super admin holder is someone
other than the Tech Lead.

---

## 2. Google Cloud, as built

Set up in DEV-78 on 2026-12-01. The scripts in `infra/` are the record of this setup:
`infra/env.sh` holds the names, `infra/00-org-and-projects.sh` creates the folder and
projects and grants the roles, and `infra/70-budget.sh` sets the budgets. The scripts
numbered 10 to 50 create what the app runs on (`docs/deployment.md`, "Setting up dev").

```
Organization: aiesecaustralia.org            954556687489
└── Folder: internal-membership-tool          656670786427
    ├── Project: aiesec-au-mt-prod            "Membership Tool - Prod"  (number 825729208626)
    └── Project: aiesec-au-mt-dev             "Membership Tool - Dev"   (number 616641897532)
Billing account: AIESECAustralia              015407-260BFC-0EBF39 (AUD), linked to both projects
```

The `system-gsuite` folder in the organization is created by Google for Apps Script
projects. Leave it alone.

### Groups and what they can do

Roles are granted to groups, never to a person, so the scripts and the access model stay the
same whoever holds the accounts. Only `aiesecaustralia.org` accounts can be members (see
§3).

| Group | Members | Roles |
|---|---|---|
| `gcp-org-admins@aiesecaustralia.org` | `hello@` (used by the Tech Lead) | **Organization:** Organization Administrator, Folder Admin, Folder Creator, Owner, Billing Account Administrator. **Both projects:** Owner. **Receives** all budget and monitoring alerts. |
| `membership-tool-developers@aiesecaustralia.org` | **none today** (devs only have `@aiesec.net` accounts) | **Dev:** Editor, Secret Manager Secret Accessor, and Cloud SQL Client on the database instance (DEV-80). **Prod:** Viewer, Logs Viewer, Error Reporting Viewer, Monitoring Viewer. No prod secrets, no prod database. Kept so devs get the right access as soon as they have `aiesecaustralia.org` accounts. |

Devs don't need Google Cloud access to build: they work locally (`make up`), and GitHub
Actions deploys to dev on merge with its own service account (DEV-81). The Tech Lead shares
logs or errors from the console when a dev needs them.

### Group settings (in admin.google.com)

| Setting | Value | Why |
|---|---|---|
| Who can join | Only invited users | |
| Who can manage members | Group owners and managers | |
| Who can view members | Group members | |
| Allow external members | Off | the groups only hold `aiesecaustralia.org` accounts |
| Who can post | `gcp-org-admins@`: **Anyone on the web**. Developers: organisation only | Google's budget and alert emails come from outside the organisation and are dropped otherwise |
| Group owners | the Workspace super admin + `hello@` | |

### Budgets

Both on the whole billing account, so every dev team project counts. Alerts at 50%, 90% and
100% of actual spend and 100% of forecast spend, to `gcp-org-admins@`.

| Budget | Amount | Why |
|---|---|---|
| Dev teams - yearly ceiling | AU$500 per calendar year | the agreed ceiling for all dev teams' hosting |
| Dev teams - monthly early warning | AU$35 per month | catches a spike within weeks instead of months |

There is **no automatic spending cap**, on purpose: the only way to cap spend is to turn off
billing, which shuts down and can delete the prod database. A person reads the alert and acts.

### Not in use

Two closed billing accounts named "My Billing Account" (`016771-69FA8C-C5E9C9`,
`01C541-66FE20-02D7FE`) exist in the organization. They aren't linked to anything. Don't
reopen them.

### Still to clean up

When the projects were created, `user:hello@aiesecaustralia.org` was given Owner on both
projects (and on the organization) directly. `hello@` already gets the same roles through
`gcp-org-admins@`, so remove the direct grants once you've confirmed `hello@` can still work
after removing them from one project. After that, no role in the organization is held by a
`user:`, which keeps the "roles go to groups" rule true when the setup grows.

---

## 3. Why `hello@` is the operator account (decision, 2026-12-04)

**Decision (Tech Lead):** all Google Cloud work, including deploys, database access and
billing, is done signed in as `hello@aiesecaustralia.org`. Only the Tech Lead (dev team
lead) has its login.

**Why:** people's own Google accounts are `@aiesec.net`, run by AIESEC International.
Workspace groups on `aiesecaustralia.org` can't hold accounts from another domain, so
`@aiesec.net` accounts can't get access through the groups. Giving each person an
`aiesecaustralia.org` account costs a Workspace licence each, so we use the one domain
account we have.

**Risks we've accepted, and how each is handled:**

| Risk | How it's handled |
|---|---|
| **One person holds all Google Cloud access.** If the Tech Lead is unavailable, nobody else can deploy, reach the prod database or act on a cost alert. | A Workspace super admin other than the Tech Lead can reset `hello@` and hand it on (§4, §1). The handover at turnover moves the login to the next Tech Lead (§6). |
| **The logs can't say who did what.** Everything appears as `hello@`. | Only one person uses the login, so `hello@` means "the Tech Lead at that date". Note any unusual action (a manual database change, a deletion request) in the incident log or deletion register. |
| **A compromised `hello@` is a compromised everything.** | Long unique password, 2-Step Verification on, used only for Google Cloud and this team's admin work, never to sign up for other services. Change the password at every handover. |
| **Devs have no console access.** | Devs don't need it to build (§2). The Tech Lead shares logs when needed. |

**Revisit if:** the team gets `aiesecaustralia.org` accounts (e.g. a free Workspace for
Nonprofits licence), or the Tech Lead role is shared. Then add those accounts to the
groups, and the roles follow with no script change.

**The `hello@` inbox (decided 2026-12-07):** `hello@` is also the shared contact mailbox.
Deletion requests are acknowledged from it, and Squarespace sends its sign-in emails there.
These roles read it: the **Tech Lead**, an **MC member (MCP or an MCVP)** and the **pro
bono software engineer**. Reading the mail doesn't mean having the login: only the Tech
Lead signs in. The others get a copy through a Gmail forwarding rule on `hello@` to their
own addresses.

**Not working yet (2026-12-07):** forwarding to addresses outside `aiesecaustralia.org` is
turned off for the domain, and the others' addresses are `@aiesec.net`. Until a super admin
allows it, only the Tech Lead reads `hello@`. To allow it for `hello@` only:

1. In admin.google.com → Directory → Organizational units, create an OU (e.g.
   `forwarding-allowed`) and move `hello@` into it.
2. Apps → Google Workspace → Gmail → End User Access → select that OU → **Automatic
   forwarding: Allow**. Save.
3. Sign in as `hello@` → Gmail settings → Forwarding and POP/IMAP → add each address. Each
   person clicks the confirmation link Gmail sends them.
4. Add a filter in `hello@`'s Gmail settings that forwards to the other addresses. Gmail's
   main forwarding setting only takes one address.

Moving only `hello@` keeps forwarding blocked for every other account on the domain.
Review who receives the copies at every handover (§6).

The copies include Google Cloud security and billing emails. That's accepted while the team
is this small (Tech Lead decision, 2026-12-07). Revisit if the team grows, e.g. send only
contact mail on and keep Google Cloud mail on `hello@`.

---

## 4. Rules for `hello@` and how to recover it

- **Who:** the Tech Lead only. The Bitwarden item holding the password and the 2-Step
  Verification backup codes is shared with the Tech Lead's position, nobody else.
- **What for:** Google Cloud work and this team's admin tasks. Not for signing up to other
  services.
- **2-Step Verification:** on. The backup codes are in the same Bitwarden item, so losing a
  phone doesn't lock the account.
- **If the Tech Lead is unavailable or has left without handing over:** a Workspace super
  admin signs in to admin.google.com → Users → `hello@` → resets the password and turns off
  2-Step Verification for a short time, then gives the login to the next Tech Lead (or a
  technical person the MC names). That person sets a new password, turns 2-Step
  Verification back on and stores both in Bitwarden. Note it in the incident log.
- **If there's no super admin either:** Google Workspace's account recovery for the domain
  proves ownership with a DNS record on Cloudflare (owned by the national team). It takes
  days. That's why there should be two super admins.
- **Once a year, at handover:** check the password and 2-Step Verification still work.

---

## 5. Changing this setup

- **Change the script, then run it.** A change made in the console must be copied into the
  matching `infra/` script and `infra/env.sh` in the same PR. Otherwise the scripts stop
  being the record, and the next person can't tell which is right.
- **Grant to a group, never a person.** The scripts can't grant a role to a person, on
  purpose. To give someone access, add an `aiesecaustralia.org` account to a group.
- **Update this doc** in the same PR when a group, role or owner changes.

---

## 6. Offboarding and handover

**When the Tech Lead hands over** (every year):

1. Give the next Tech Lead the `hello@` Bitwarden item, and remove your own access to it.
2. The next Tech Lead changes the `hello@` password, moves 2-Step Verification to their own
   phone and generates new backup codes. Store both in Bitwarden.
3. Rotate the prod database passwords and the EXPA production client secret: add a new
   version in Secret Manager, then redeploy the Cloud Run service so it picks up the new
   version.
4. Check who gets copies of `hello@`'s mail (§3), and remove anyone who has left. Check at
   least one super admin holder is someone other than you (§1).
5. Update this doc's owners table (§1) with the handover date.

**When anyone leaves a role that had access:**

1. Remove them from the GitHub teams.
2. Remove them from the Bitwarden collection.
3. Remove them from Cloudflare, Squarespace, Jira and Snyk if they were members.
4. If they knew a shared login (the EXPA developer account or `hello@`): change it, and
   update Bitwarden.
5. If they had any Workspace group membership (only `aiesecaustralia.org` accounts can):
   remove it.
6. Revoke their app sessions:
   `UPDATE user_session SET revoked_at = now() WHERE person_id = …;`
7. Close their `membership` in the app (removes app access).
8. Update the owners table (§1) with their successor.
