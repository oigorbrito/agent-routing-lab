# Preparação da implantação RouterBench Fase 2

[English](PHASE2-DEPLOYMENT.md) | [Português (Brasil)](PHASE2-DEPLOYMENT.pt-BR.md)

Este guia transforma o pacote validado da Fase 2 em entradas locais para o runtime. Não treina, recalibra, executa benchmark, acessa dados retidos/de teste nem chama provedores pagos de modelos.

## 1. Obtenha o pacote treinado na máquina de implantação

O pacote de treinamento original está anexado à execução `47152552477`. O workflow obrigatório de verificação de PR também espelha esse ZIP imutável em um artefato chamado `routerbench-phase2-trained-artifacts-preserved`, com retenção de 90 dias, para que a cópia de implantação não dependa do artefato original de curta duração. Localize a execução smoke mais recente e baixe o pacote preservado diretamente com GitHub CLI:

```bash
gh run list --workflow verify.yml \
  --repo oigorbrito/agent-routing-lab --limit 5
gh run download <SMOKE_RUN_ID> \
  --repo oigorbrito/agent-routing-lab \
  --name routerbench-phase2-trained-artifacts-preserved \
  --dir artifacts/phase2-archive
```

O arquivo baixado é o ZIP imutável original. Extraia-o em `artifacts/phase2` antes de executar a validação e o provisionamento abaixo. O workflow obrigatório de verificação carrega esta cópia retida após recuperar o artefato de treinamento e antes de executar qualquer smoke nativo.

Valide antes de carregar pesos:

```bash
PYTHONPATH=. python scripts/validate_phase2_artifacts.py --artifacts-dir artifacts/phase2
```

O validador verifica a proveniência e todos os SHA-256 do pacote. Interrompa se houver qualquer falha.

## 2. Provisione o runtime nativo FrugalGPT

Instale o mesmo perfil de compatibilidade Transformers usado pela execução de treinamento bem-sucedida:

```bash
python -m pip install "numpy>=1.26,<3" "transformers==4.45.2" \
  torch accelerate evaluate datasets scikit-learn scipy pandas smart-open \
  huggingface_hub safetensors
```

Converta os dois diretórios de scorer treinados para o layout exato de diretórios folha esperado pelo `LLMCascade.load()` nativo fixado. A conversão preserva a ordem de modelos calibrada, orçamento, thresholds e quantis. Ela também obtém o tokenizer em uma revisão imutável do Hugging Face e registra hashes SHA-256 para o runtime provisionado:

```bash
PYTHONPATH=. python scripts/provision_phase2_frugalgpt.py \
  --package-dir artifacts/phase2 \
  --output-dir artifacts/phase2-frugalgpt \
  --download-tokenizer
```

O layout resultante é:

- `native-cascade/cascade_strategy.json`
- `native-cascade/<weak-service-id>/config.json` e pesos do scorer
- `native-cascade/<strong-service-id>/config.json` e pesos do scorer
- `tokenizer/` — tokenizer DistilBERT fixado, fora da árvore da cascata para o FrugalGPT não o confundir com um scorer
- `runtime-manifest.json` — IDs dos modelos, valores de calibração, revisão do tokenizer e hashes SHA-256 por arquivo

## 3. Exercite os scorers treinados sem credenciais de provedor

O script de smoke nativo carrega a implementação upstream FrugalGPT fixada, carrega os dois cabeçalhos classificadores treinados e executa o loop de decisão original `LLMCascade.get_completion()`. A fixture do provedor é sintética; não há chamadas externas a LLM e os custos não representam faturamento.

Crie uma fixture a partir do manifest gerado:

```bash
python - <<'PY'
import json
from pathlib import Path
root = Path("artifacts/phase2-frugalgpt")
manifest = json.loads((root / "runtime-manifest.json").read_text())
fixture = {
    model_id: {
        "answer": "Offline integration smoke response.",
        "cost": 0.001 * (index + 1),
    }
    for index, model_id in enumerate(manifest["model_ids"])
}
(root / "providers.fixture.json").write_text(json.dumps(fixture, indent=2))
(root / "budget.txt").write_text(str(manifest["budget"]))
PY
```

Faça checkout do commit upstream exato e execute o smoke:

```bash
mkdir -p upstream
git clone https://github.com/stanford-futuredata/FrugalGPT.git upstream/FrugalGPT
git -C upstream/FrugalGPT checkout 2b23e6acbd4b39f71912816640dcc59e45aa4b5e
PYTHONPATH=.:upstream/FrugalGPT/src python scripts/frugalgpt_native_cascade_smoke.py \
  --upstream-src upstream/FrugalGPT/src \
  --artifact-dir artifacts/phase2-frugalgpt/native-cascade \
  --providers-json artifacts/phase2-frugalgpt/providers.fixture.json \
  --budget "$(cat artifacts/phase2-frugalgpt/budget.txt)" \
  --tokenizer-dir artifacts/phase2-frugalgpt/tokenizer \
  --score-max-length 128 \
  --query "Operational smoke test"
```

Um resultado aprovado comprova que os pesos do scorer, tokenizer, estratégia nativa e cascata upstream funcionam juntos com adaptadores determinísticos de provedor. Não comprova que uma conta comercial de provedor esteja configurada nem que haja prontidão para tráfego de produção.

## 4. Provisione e execute o roteador/verificador nativo LRE

Os artefatos LRE exigem o snapshot exato do Sentence-Transformers usado no treinamento. Provisione-o e valide-o contra o hash de árvore registrado no pacote:

```bash
PYTHONPATH=. python scripts/provision_phase2_embedding.py \
  --package-dir artifacts/phase2 \
  --output-dir artifacts/phase2-lre-embedding
```

Faça checkout da implementação upstream exata e instale o runtime de CPU:

```bash
git clone https://github.com/mangnit/llm-routing-engine.git upstream/llm-routing-engine
git -C upstream/llm-routing-engine checkout 0e1bf796e1d9599d33776d5ae5d9f91931df5c88
python -m pip install "numpy>=1.26,<2" "pandas>=2.2,<3" \
  "sentence-transformers==3.3.1" "transformers==4.45.2" torch
```

Execute os gates nativos treinados de ponta a ponta com texto sintético. O script de smoke valida o pacote e o hash da árvore de embeddings, carrega os pesos reais do roteador e verificador com `RouterGate.load()` e `VerifierParams.load()`, codifica entradas usando o snapshot local fixado e executa o caminho de roteamento e cascata/verificador no `CascadeEngine` genérico e pela entrada pública `HarnessRuntime.run()`. Respostas e custos dos modelos são fixtures determinísticas; não há chamadas a provedores:

```bash
mkdir -p upstream
git clone https://github.com/mangnit/llm-routing-engine.git upstream/llm-routing-engine
git -C upstream/llm-routing-engine checkout 0e1bf796e1d9599d33776d5ae5d9f91931df5c88
export PHASE2_PACKAGE="$PWD/artifacts/phase2"
export RUNNER_TEMP="$(mktemp -d)"
PYTHONPATH=.:upstream/llm-routing-engine python scripts/lre_native_gates_smoke.py
```

O script provisiona o snapshot de embeddings fixado em `$RUNNER_TEMP` e grava ali `lre-smoke-result.json`. Ele exige o diretório validado do pacote em `PHASE2_PACKAGE` e o checkout upstream fixado no caminho relativo exato mostrado acima.

O adaptador aceita embeddings normalizados de consulta/resposta fornecidos pelo chamador. Em uma integração de serving, use este encoder fixado para ambos os vetores e passe os diretórios validados `lre-router` e `lre-verifier` por `router_artifact_dir` e `verifier_artifact_dir`. Os valores calibrados `alpha_cascade_default` e `tau_default` são carregados da configuração treinada do verificador, salvo substituição explícita.

Um smoke aprovado demonstra que os gates LRE treinados e o modelo de embeddings fixado executam no harness com fixtures determinísticas de modelos. Não comprova conectividade real com provedores, credenciais configuradas, serving hospedado nem prontidão para produção.

## 5. Conecte provedores reais de modelos

Chamadas a provedores são injetadas explicitamente, não inferidas a partir dos nomes dos modelos. Para FrugalGPT, forneça um callable para cada ID exato de serviço; cada callable deve retornar `(generated_text, actual_cost_in_the_same_currency_as_the_policy)`. Para LRE, cada `ModelBinding.generate` deve retornar um `ModelResponse` com custo e uso informados pelo provedor. Carregue credenciais do gerenciador de segredos da implantação ou do ambiente, nunca do controle de código-fonte nem de arquivo de configuração commitado.

O repositório fornece uma factory operacional LRE (`deployment.operational_factory:build_run`, descrita na seção 5a). Uma factory personalizada segue o mesmo contrato e pode ser criada pelo operador como função importável no pacote próprio de implantação, retornando `(HarnessRuntime, RunRequest)`. O exemplo usa o vínculo HTTP protegido; ele não é fornecido aqui e deve ser completado pelo operador:

```python
# operator-owned module, for example mydeploy/build.py (not in this repository)
from cascade.contracts import RunRequest
from deployment.provider_config import load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding

def build_run():
    config = load_provider_config()          # live mode is off unless explicitly enabled
    if not config.enabled:
        raise SystemExit("live provider mode is disabled")
    weak, _ = build_guarded_http_model_binding(
        config, model_id="...", endpoint_url="https://...",
        input_price_per_million=..., output_price_per_million=...)  # operator-supplied rates
    strong, _ = build_guarded_http_model_binding(...)  # same pattern for the strong tier
    # ... assemble HarnessRuntime with the LRE or FrugalGPT bindings and the models ...
    request = RunRequest(task="...", weak_model_id="...", strong_model_id="...")
    return runtime, request
```

Este repositório não fornece tarifas. Execute a factory do operador com:

```bash
PYTHONPATH=.:mydeploy python scripts/run_harness.py --factory mydeploy.build:build_run
```

A CLI imprime uma resposta JSON normalizada e fecha os recursos pertencentes aos adaptadores.

### 5a. Factory operacional LRE com configuração externa sem segredos

`deployment.operational_factory:build_run` monta o runtime LRE protegido e uma única solicitação. Entradas:

1. **Arquivo JSON externo** indicado por `ARL_OPERATIONAL_CONFIG`, armazenado fora do repositório. Comece por `deployment/operational_config.example.json`. Ele declara o diretório do pacote Fase 2 validado, snapshot provisionado de embeddings e seu manifest, texto de uma tarefa e, para cada nível, o ID de modelo congelado, endpoint HTTPS e tarifa. Chaves desconhecidas são recusadas, portanto não coloque credenciais no arquivo. O par de modelos é fixado em `mistralai/mistral-7b-chat` e `gpt-4-1106-preview`.
2. **Ambiente** lido por `deployment.provider_config`: `ROUTING_LIVE_ENABLED=true`, `ROUTING_PROVIDER=openai-compatible-chat-completions`, `ROUTING_API_KEY_ENV=<NAME>`, onde `<NAME>` está definido no ambiente ou gerenciador de segredos, além de `ROUTING_MAX_COST_USD`, `ROUTING_MAX_CALLS`, `ROUTING_REQUEST_TIMEOUT_SECONDS` e dos limites agregados obrigatórios `ROUTING_TOTAL_MAX_COST_USD` e `ROUTING_TOTAL_MAX_CALLS`.

`engine_max_calls` (padrão 2) limita chamadas de modelos do engine na execução. Um modelo diferente do par congelado da Fase 2 só é aceito com o bloco `substitution` completo (`reason`, `approved_by`, `authorization_reference` e `scope: operational-smoke-only`). Valores de espaço reservado como `REQUIRED_...` são recusados. A substituição é registrada nos metadados da solicitação.

Antes de criar qualquer vínculo HTTP, a factory verifica o opt-in de execução ao vivo, valida o pacote com `validate_phase2_artifacts`, confere a proveniência do pacote (`held_out_test_access=false`) e a identidade dos embeddings dos artefatos LRE e verifica o snapshot contra seu manifest por hashes de arquivo. Carrega o embedding com `local_files_only=True`. Construir a factory não faz chamadas a provedores.

```bash
PYTHONPATH=.:upstream/llm-routing-engine ARL_OPERATIONAL_CONFIG=/secure/path/run.json \
  python scripts/run_harness.py --factory deployment.operational_factory:build_run
```

Orçamento: `ROUTING_TOTAL_MAX_COST_USD` e `ROUTING_TOTAL_MAX_CALLS` são **obrigatórios** quando o modo ao vivo está habilitado e formam um teto agregado compartilhado por todos os vínculos de modelo da execução. `ROUTING_MAX_COST_USD` e `ROUTING_MAX_CALLS` continuam sendo tetos por modelo. O teto efetivo é o menor dos dois. Custos calculados pela tarifa são estimativas, não faturas. Só inicie a execução após autorização explícita. Consulte `docs/LIVE-PROVIDER-TEST-PLAN.md`.

## Limite operacional

- Este guia fornece o provisionamento do scorer/estratégia/tokenizer nativo FrugalGPT.
- Este guia fornece o provisionamento e a validação de hash do snapshot de embeddings LRE.
- O repositório não fornece chaves de API, clientes SDK, serviço de API hospedado, autenticação, limitação de taxa, novas tentativas ou segredos de implantação. Esses itens dependem do ambiente e devem ser fornecidos pelo operador.
- O workflow smoke usa somente respostas e custos sintéticos de provedores. Não se pode inferir faturamento nem qualidade voltada ao usuário a partir dele.
- A Fase 3 e toda avaliação retida/de teste continuam sob gates separados.
