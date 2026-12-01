# Architecture

**STATUS: IMPLEMENTED BASELINE — UPSTREAM ADAPTERS NOT YET INTEGRATED**

## Purpose

Run comparable experiments against individual modules from independent upstream projects without adopting or forking those projects as a whole.

## System boundary

This repository owns the adapter contract, experiment invocation boundary, process isolation, conformance checks, and normalized result envelope. Upstream repositories own their implementation, release cadence, and native semantics.

## Components

- `adapter_lab.contract`: manifest, request/result data structures, and the adapter protocol.
- `adapter_lab.process.JsonProcessAdapter`: one-shot JSON-over-stdio subprocess bridge.
- `adapter_lab.conformance`: reusable checks that every adapter must satisfy.
- `tests/test_adapter_contract.py`: executable tests for the common contract and process bridge.

## External interfaces

The process bridge accepts one JSON object on stdin and emits one JSON object on stdout. Diagnostics are written to stderr. The request and response include a protocol version. Commands are argv arrays and execute with `shell=False`.

## Data flow

Experiment input → adapter request → isolated adapter process → structured response → normalized `EvaluationResult` containing output, elapsed time, usage, and metadata.

## Trust boundaries

Each upstream adapter is an external executable boundary. It receives only the input and environment explicitly supplied by the caller. It runs with the current process user's OS permissions; this is process isolation, **not** a security sandbox. Do not execute untrusted adapters or upstream code without OS/container-level restrictions.

## Invariants

- No upstream project is copied into this repository by default.
- Adapter capabilities are explicit and must be backed by tests.
- Errors, timeouts, malformed output, and protocol mismatches fail closed.
- No hidden retries or silent semantic substitutions.
- An adapter can be removed without modifying other adapters.
- Contract conformance does not establish upstream quality or semantic equivalence.

## Decision log

- Use a minimal, language-neutral JSON-over-stdio boundary for external modules, with a Python protocol for in-process adapters.
- Start each evaluation in a fresh process to prevent accidental state carry-over between experiments.
- Defer real upstream integrations until each exact module/API has been inspected and can be tested with a real execution.
