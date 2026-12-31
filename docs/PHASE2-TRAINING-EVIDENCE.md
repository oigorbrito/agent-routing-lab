# Phase 2 training evidence — run 47152552477

**Status (2026-12-04):** the original training log is archived, the row identity used by the training process is traced to the package provenance and to an independent corpus-gate log, and the retained package is recoverable and verifiable outside the Actions artifact store. This closes the two `NOT_VERIFIABLE` items (`calibration.validation_only`, `training.train_only`) of `docs/phase2-audit/run-47152552477.json` (PR #48). It is not a model-quality result and not a held-out result.

Machine-readable record: [`evidence/phase2-training/MANIFEST.json`](evidence/phase2-training/MANIFEST.json).

## What was checked

| Claim | Evidence | Result |
|---|---|---|
| The training job read only train/validation rows | Training log: manifest counts `26266/2925` asserted and verified; extraction of 16 allowlisted files and "test partition was not extracted"; `[embed] encoding 29191 texts` twice (= 26,266 + 2,925) | Recorded in the log |
| The rows used at runtime have the pinned identity | `validate_training_inputs` recomputes partition SHA-256s, checks every `query_id` against the pinned source row and normalized prompt, forbids train/validation overlap, and writes the hashes to `provenance.json` in the same process before loading rows | Hashes: train `4fd05ea7…`, validation `b0cad73c…` |
| The same partition bytes were produced by the corpus gate | Corpus gate run 46901600809 logs `train_sha256` and `validation_sha256` identical to the training provenance | Independent match |
| Package hashes match the attested provenance | `provenance.json` (whose `artifacts_sha256` the workflow refreshed before attestation) is attested by GitHub (`gh attestation verify` exit 0; unrelated-file control exit 1); all 12 `artifacts_sha256` entries match the downloaded ZIP | PASS |
| Retained package is the one that was produced | ZIP SHA-256 `e6de2225…` equals the value in the training log (line 3183) and the preserved artifact | PASS |

## Local custody (2026-12-04)

A verified copy is kept outside the repository:

- `D:\arl_evidence\phase2\` contains the package ZIP, its `provenance.json`, the two original logs, the manifest, the attestation verification output, the validator output on the extracted package, `SHA256SUMS` and `RESTORE.md`.
- `C:\arl_evidence_copy\phase2\` is a second copy on another volume of the same machine. It is not an independent backup.
- `sha256sum -c SHA256SUMS` passed for every file in both copies.

Restore and backup instructions: `D:\arl_evidence\phase2\RESTORE.md`. An independent off-host backup has not been made and needs a destination chosen by the user.

## Audit reassessment

See `docs/phase2-audit/REASSESSMENT-2026-12-04.md`. The audit remains PASS 15, NOT_VERIFIABLE 2, verdict INCOMPLETE. The two open items are not promoted.

## What is not established by the log

- The training log does not print per-line hashes. Row identity is established at partition level (SHA-256 of each file) plus the per-row `query_id` derivation check enforced by the code before training. That is the strongest identity available without re-reading the corpus.
- The manifest digest `55a91f3a…` is recorded in the provenance and the pins document, but the corpus-gate log prints only the manifest paths.
- The training runner temporarily held the full corpus archive, including test bytes, and extracted only the allowlist. This disclosure from the audit remains valid.

## Recovery after GitHub retention expires

CI no longer names the expired artifact. `scripts/fetch_phase2_package.py` selects the newest unexpired `routerbench-phase2-trained-artifacts-preserved` copy, unwraps it, and accepts it only if the inner `routerbench-phase2.zip` matches SHA-256 `e6de2225…`. A copy that does not match fails closed and is never written as the archive. Verified locally against the live repository on 2026-12-04 (read-only API calls; exit 0).

- The original Actions artifact `15764298228` returns HTTP 404 (expired 2026-12-04T19:29:18Z). Do not rely on it.
- The preserved copy `routerbench-phase2-trained-artifacts-preserved` is mirrored by every PR verification run. Current retention ends 2027-03-04. Example: artifact `15880881031` from run `47408396212` (head `e5b6bf2`).
- Verification anchors that do not depend on any Actions artifact: ZIP SHA-256 `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2`, `provenance.json` SHA-256 `220eb2bf…`, the attestation `75977158`, and the Rekor entry `4233982433`.
- A local verified copy exists outside the repository. The ZIP (495 MB) is not committed to Git. Long-term off-GitHub storage is a separate action that requires explicit user authorization (see the Block 1 report).

Recovery and verification commands:

```bash
gh run download <RUN_ID> --repo oigorbrito/agent-routing-lab \
  --name routerbench-phase2-trained-artifacts-preserved --dir artifacts/phase2-archive
sha256sum artifacts/phase2-archive/routerbench-phase2.zip   # expect e6de2225...c0c2
PYTHONPATH=. python scripts/validate_phase2_artifacts.py --artifacts-dir artifacts/phase2
gh attestation verify provenance.json --repo oigorbrito/agent-routing-lab   # after extracting provenance.json
```
