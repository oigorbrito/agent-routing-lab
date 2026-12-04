# v0.0.1 publication checklist

**Status: completed on 2026-12-04.** Release: https://github.com/oigorbrito/agent-routing-lab/releases/tag/v0.0.1 (tag `v0.0.1` on commit `b4788afc65416c16f8db7367227db3e72501750c`).

Scope: the operational harness. Scientific limitations are documented and are not listed here. See `BLOCO3-SCIENTIFIC-CLOSURE.md`.

| # | Item | Status | How it was verified |
|---|---|---|---|
| 1 | Final validation of the release commit (suite, harness, CI on the same tree) | Done | Suite 489 OK on Python 3.12 and in a clean Python 3.11 install; harness exit 0; CI on PR #55 head with the same tree as `b4788af` |
| 2 | License selected and committed | Done | Apache-2.0 `LICENSE`, `NOTICE`, `THIRD-PARTY-NOTICES.md`; harness `OSPS-LE-03.01` PASS |
| 3 | Explicit authorization to publish and to create the tag | Done | Authorization of 2026-12-04 |
| 4 | Release-conditioned OSPS checks run after the release is observed | Done | See `policy/project-state.json` update and the post-release report |
| 5 | Platform settings | Done in part | Dependabot alerts enabled by API. Owner confirmed 2FA active. Ruleset `protect-default-branch` active, verified by API |
| 6 | Off-host backup of the Phase 2 package | Done | Google Drive copy; SHA-256 `aa361ed8255693440ed3d54dba50ef681f2a66f973e8d402cd9c4b65a885b59f` confirmed by the owner |

Not on this list, by design: the NOT_VERIFIABLE audit items, the substitute-model calibration limits, the unreconciled billing, the optional experiments (PR #42, issue #38), and the post-release backlog (`BACKLOG-POST-RELEASE.md`).
