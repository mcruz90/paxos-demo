# ADR-0005: Dual-branch strategy — `demo` (mock UI) vs `main` (real build)

- **Status:** Accepted (amended 2026-07-17 by [ADR-0016](0016-single-shell-capability-manifest.md); amended 2026-12-28 — see §Amendment 2026-12-28)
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

## Amendment 2026-12-28

**Status: Accepted** (confirmed by May on 2026-12-28 23:03 EST, resolving the 2026-12-19 draft amendment's open questions after PR #44 synced `main` with `demo` at `159777c`).

- **The Decision section above stands.** `main` is the real build holding the latest live code. `demo` is the presentation branch running on fixture data (simulated mode, [ADR-0016](0016-single-shell-capability-manifest.md)).
- **Target branch:** Feature branches target `main`.
- **Sync policy:** `demo` syncs from `main` only on May's explicit presentation sync (not automatically on every merge).
- **Live model calls on `demo`:** `demo` never makes live model calls by default (it runs off fixtures so LLM API costs do not run up).
