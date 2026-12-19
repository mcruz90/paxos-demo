# ADR-0005: Dual-branch strategy — `demo` (mock UI) vs `main` (real build)

- **Status:** Accepted (amended 2026-07-17 by [ADR-0016](0016-single-shell-capability-manifest.md); amendment 2026-12-19 Proposed, not yet accepted by May; see §Amendment 2026-12-19)
- **Date:** 2026-07-02 (backfilled; strategy set at project inception)
- **Decided by:** May

## Context

The repo serves two audiences at once: a **portfolio demo** that must look
polished and run flawlessly offline, and a **real build** whose value is
correctness, tests, and architecture. Mixing them on one branch forces bad
trade-offs in both directions (demo polish blocking backend refactors; WIP
backend breaking the deployed demo).

## Decision

- **`demo`** is the presentation branch: the polished scenario-driven UI,
  deployed automatically to DigitalOcean as a static site (`app.yaml`,
  `deploy_on_push: true`). It runs entirely on fixture data and never
  requires a backend. Implementation specifics stay off this branch.
- **`main`** is the real build: backend pipeline, golden set, CI gates,
  hardening work. Feature branches (TDD vertical slices) merge here.
- The demo UI's scenario fixtures mirror the golden-set anchors so the two
  branches tell the same domain story (parity-guarded — see
  [ADR-0004](0004-golden-set-canonical-dataset.md)).
- Known intentional debt is allowed on the demo side and documented as such
  in CLAUDE.md (the `App.tsx` god file, `scenarios.tsx` size) — it is not a
  license for debt on `main`.

## Consequences

- The deployed demo is stable regardless of backend churn.
- **Amendment (2026-07-17, ADR-0016 single shell):** the demo is no longer a
  *separate mock UI* — it is the product shell running the simulated data
  source (`VITE_API_BASE_URL` unset). Branch/deploy mechanics above are
  unchanged; "implementation specifics stay off this branch" softens to "the
  demo branch deploys with live mode off." Per-unit honesty moves from
  branch separation to the capability manifest
  ([13-capability-manifest.md](../13-capability-manifest.md)).
- Periodic `demo` ↔ `main` syncs are manual and must be deliberate (the
  branches have merged before; conflicts concentrate in shared frontend
  files).
- Anyone reading the repo must know which branch they're on before judging
  it — the demo branch is *supposed* to be a mock. This ADR is the pointer.

**Amendment (2026-12-03, fact check, no decision):** all current work lands on `demo` (the one product shell, ADR-0016); `main` has not moved since 2026-07-10 (`e699763`) — 410 commits ahead of `main` on 2026-12-02. The two-branch table above no longer describes the repo. Retiring `main`, or syncing it, is for the owner to decide.

## Amendment 2026-12-19

**Status: Proposed** (until May accepts it). Decision source: May's note on the 2026-12-19 decision card
(revise): `demo` is what is presentation-ready; `main` should have the latest state of the project, because it runs
the live code; `demo` works off fixtures, so it runs up no LLM API costs.

- **The Decision section above stands.** `main` is the real build and holds the latest live code: backend
  pipeline, model calls, CI gates. `demo` is the presentation branch and runs on fixture data (simulated mode,
  ADR-0016), with no live model calls.
- **The drift is the error, not the rule.** Since 2026-07-10 all work landed on `demo` and `main` did not move
  (see the 2026-12-03 fact check). PR #44 (T-51) brings `main` up to date with `demo`; it is not merged.
- **After PR #44 merges, feature branches target `main`.** `demo` takes changes from `main` only when the
  presentation needs them, in a deliberate sync, and keeps running on fixtures.
- Parity (ADR-0004) and honest per-unit capability (ADR-0016) stay as they are.
