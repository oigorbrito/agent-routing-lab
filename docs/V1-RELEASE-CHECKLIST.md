# v1.0 publication: strictly required items

Scope: the operational harness. Scientific limitations are documented and are not listed here. See `BLOCO3-SCIENTIFIC-CLOSURE.md`.

| # | Item | Status | Who |
|---|---|---|---|
| 1 | Final validation of the release commit (suite, harness, CI on the same tree) | Done on main `3f01529` for the code; re-run on the final commit | Agent, before tagging |
| 2 | License selected and committed (OSPS-LE-03.01 is a local GAP) | **Open** | User decision |
| 3 | Explicit authorization to publish and to create the tag | **Open** | User |
| 4 | Release-conditioned OSPS checks run after the release is observed; every new gap reported | Not yet applicable (no release) | Agent, after tag |
| 5 | Platform settings verified: MFA, branch protection, deletion protection, collaborator permissions | `UNKNOWN_EXTERNAL` locally | User, on the platform |
| 6 | Decision on the off-host backup of the Phase 2 package (or documented acceptance of the risk) | **Open** | User |
| 7 | Status and roadmap consistent with the verified state | Done in this block | Agent |

Not on this list, by design: the NOT_VERIFIABLE audit items, the substitute-model calibration limits, the unreconciled billing, the optional experiments, and the post-v1.0 backlog.
