# Design docs

Decisions that shape the system, written for a reader with no prior context. Each one says
what was decided, why, and what's still open.

| Doc | What it decides |
|---|---|
| [`gcp-deployment.md`](gcp-deployment.md) | Hosting on Google Cloud (Cloud Run, Cloud SQL, Firebase Hosting), EXPA sign-in, environments, CI/CD, access, costs, privacy and operations |
| [`positions-functions-screens.md`](positions-functions-screens.md) | Why positions and functions are managed on two separate screens with separate permissions |
| [`tracking-and-goals.md`](tracking-and-goals.md) | How weekly numbers are entered (scorecard grid, team table) and goals set, who may do which, and why (research and decisions D1–D16) |
| [`expa-member-sync.md`](expa-member-sync.md) | **Draft.** What EXPA can supply about LC structure (who holds which position and function), and a proposal to sync it next to manual Add member |

Other decisions live next to the thing they describe: the schema in `docs/data-model.md`,
sign-in in `docs/auth.md`, the demo scope in `docs/mvp-definition.md`, the product in
`docs/membership-tool-requirements-spec.md`.

**Working plans and specs** (step-by-step implementation plans, drafts) are kept locally in
`.claude/`, which is git-ignored. Anything in them that needs to outlast the work goes into a
doc here or in `docs/`.
