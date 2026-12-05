# Provider configuration: real providers are documented, not activated

[English](PROVIDER-CONFIGURATION.md) | [Português (Brasil)](PROVIDER-CONFIGURATION.pt-BR.md)

**Status:** the repository contains an HTTP adapter (`adapters/http_model.py`) and a local simulator. **No real provider is configured, called or tested.** Nothing in this repository makes a paid request, and no real credential is stored here. This document describes how a caller would configure a real endpoint. Enabling one is a deployment decision, outside this repository.

## What exists

- `HttpModelConfig` validates the endpoint and the timeouts before any request is made.
- `HttpModel` implements the cascade model contract over the JSON request and response described in `docs/SMOKE-TESTING.md`.
- The adapter refuses URLs with embedded credentials, query strings or fragments, and schemes other than `http` and `https`.
- The adapter ignores environment proxies. Requests go only to `base_url`.
- The API key is never included in `repr` or in error messages.

## What a real endpoint would need that this repository does not provide

1. **A provider that speaks this request contract.** The contract in this repository is generic and was defined for testing. Most public provider APIs use a different request and response format. An adapter for a specific provider would need its own mapping, tested against that provider's documented behaviour.
2. **Cost data from the provider.** The adapter reads a `cost` field. A real provider may report usage in tokens and prices, which would require a pricing table, and that table is not in the repository.
3. **Credentials in a secret store.** The adapter takes the key as a string. How that string reaches the process is the deployment's responsibility. Do not place keys in the repository, in examples, in fixtures, or in logs. The trace store redacts credential-like values, but it is not a secret store.
4. **A budget owner.** Before any real call, someone must own the spending limit, and the run configuration must set `max_cost` and `max_calls`.
5. **Explicit authorisation.** Consistent with `docs/BENCHMARK-PREPARATION.md` and `AGENTS.md`, a real provider call is not made without explicit user authorisation for that provider and budget.

## How to configure a real endpoint, once authorised

```python
import os
from adapters.http_model import HttpModel, HttpModelConfig

model = HttpModel(HttpModelConfig(
    base_url="https://provider.example.com",          # the real endpoint, set by the deployment
    model_id="model-id-from-the-provider",
    api_key=os.environ["PROVIDER_API_KEY"],          # read from the environment at runtime; never hard-coded
    path="/v1/generate",
    require_auth=True,                               # refuse to start without a key
    attempt_timeout_s=10.0,
    total_timeout_s=30.0,
    max_attempts=3,
    estimated_cost=0.02,                             # a caller estimate, used only for pre-call budget checks
))
```

Before the first real call, check:

- the endpoint's documented request and response match the contract in `docs/SMOKE-TESTING.md`, or an adapter has been written for it;
- the key is in the environment, not in a file that could be committed;
- `max_cost`, `max_calls` and the time limits are set on the request;
- the trace store is a new file, and its contents are treated as sensitive;
- a first call is made against the smallest acceptable input, with the budget owner informed.

## Defaults that keep providers off

- `HttpModelConfig` has no default endpoint.
- The smoke command, the end-to-end example and the tests use only `127.0.0.1` simulators. The smoke command has no option to target another host.
- Required CI makes no provider call and references no secret. The only workflow that reads a credential is `jules-api-connectivity`, a manual (`workflow_dispatch`) connectivity check that performs no model call. The `integration_tests/` live tests need the native upstream checkouts and are not part of the offline suite.

## What is not proven

- That any real provider accepts the adapter's request format.
- That the adapter's retry and error mapping matches any real provider's documented error codes.
- That a real provider's reported cost matches the invoice.
- Latency, availability and rate-limit behaviour of any real service.
