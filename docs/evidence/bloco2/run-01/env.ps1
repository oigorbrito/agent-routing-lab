# Run 01 environment. Contains NO credential. Dot-source it in the operator session:  . .\env.ps1
$env:ARL_OPERATIONAL_CONFIG = "D:\arl_bloco2\run-01\config.json"
$env:ROUTING_LIVE_ENABLED = "true"
$env:ROUTING_PROVIDER = "openai-compatible-chat-completions"
$env:ROUTING_API_KEY_ENV = "ARL_PROVIDER_API_KEY"
$env:ROUTING_MAX_COST_USD = "0.01"
$env:ROUTING_MAX_CALLS = "1"
$env:ROUTING_TOTAL_MAX_COST_USD = "0.01"
$env:ROUTING_TOTAL_MAX_CALLS = "1"
$env:ROUTING_REQUEST_TIMEOUT_SECONDS = "60"
# The key itself is entered by the operator in the session only (see docs/LIVE-PROVIDER-TEST-PLAN.md section 6).
