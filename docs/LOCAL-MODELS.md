# Local models (Ollama): a real model with no account and no cost

**Status:** the code path below is covered by offline tests against a fake loopback server (`tests/test_local_ollama_path.py`). **It has not been run against a real Ollama server in CI.** The first real run is the operator's, on their own machine.

## What this adds

- `ChatCompletionsHTTPAdapter` accepts a **zero rate card** (`input_price_per_million=0`, `output_price_per_million=0`) **only for a loopback endpoint** (`localhost`, `127.0.0.1`, `::1`). A remote provider must still declare its prices. Calls on a zero rate card report `cost_source="local_zero_rate_card"`, so traces never pass a local run off as provider billing.
- `ROUTING_KEYLESS_LOOPBACK=1` lets live mode start **without a credential**. It cannot be combined with `ROUTING_API_KEY_ENV`, and the provider factory then refuses every endpoint that is not loopback. No `Authorization` header is sent.
- `examples/ollama_cli/factory.py`: two Ollama models behind the generic `cascade` path (`WeakFirstStrategy`), through the same `GuardedProvider` and shared `BudgetLedger` as a paid provider.
- `scripts/ollama_preflight.py`: checks the server, that both models are already pulled, their reported capabilities (including tool calling) and that `/v1/chat/completions` returns token usage. It downloads nothing.

The `cascade` execution path comes from PR #59. The trained LRE path (`deployment/operational_factory.py`) is unchanged: it still requires the frozen model pair or an explicit substitution, because its router was trained for that pair.

## Run it

```bash
ollama pull gemma3:1b
ollama pull gemma3:4b

export ROUTING_LIVE_ENABLED=1
export ROUTING_PROVIDER=openai-compatible-chat-completions
export ROUTING_KEYLESS_LOOPBACK=1
export ROUTING_TOTAL_MAX_COST_USD=0.01      # a ceiling is mandatory even though local calls cost 0
export ROUTING_TOTAL_MAX_CALLS=2
export ROUTING_REQUEST_TIMEOUT_SECONDS=300  # CPU inference can be slow; the default is 30

python scripts/ollama_preflight.py
python scripts/run_harness.py --factory examples.ollama_cli.factory:build_run \
    --trace-db runs/ollama-trace.sqlite
```

On Windows PowerShell, set each variable with `$env:NAME = "value"`.

Optional: `ARL_OLLAMA_URL` (default `http://127.0.0.1:11434`), `ARL_WEAK_MODEL` and `ARL_STRONG_MODEL` (defaults `gemma3:1b` and `gemma3:4b`), `ARL_TASK` and `ARL_EXPECT` (default: "What is 17 + 25?" and `42`).

The verifier only checks that `ARL_EXPECT` appears in the answer. A `success` proves that the cascade ran end to end on a real local model. It does not measure model quality.

## WSL2 with Ollama on Windows

Plain HTTP is accepted only on loopback. From WSL2, Ollama running on Windows is usually reached through the host's private address (for example `172.x.x.x`), which the harness refuses. Use one of these:

1. Run Python and Ollama on the same side: both on Windows, or both inside WSL2.
2. Turn on WSL mirrored networking, so that `localhost` inside WSL2 reaches Windows. In `%UserProfile%\.wslconfig`:

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   Then run `wsl --shutdown` and open WSL again. `python scripts/ollama_preflight.py` confirms the connection.

The harness does not accept private-network addresses over plain HTTP. That would send prompts unencrypted across a network interface.

## Tool calling

The textual cascade does not use tools. The agentic MVP (PR #58) does. `scripts/ollama_preflight.py` prints `tool calling: yes|no` from Ollama's `/api/show` capabilities. Check it before choosing a model for the agentic path.

## What is not proven

- That a specific Ollama version returns `usage` on `/v1/chat/completions`. The preflight checks this on the operator's machine.
- Latency and memory use on any given machine.
- Answer quality of any model.
