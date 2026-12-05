# Agent Routing Lab

[English](README.md) | [Português (Brasil)](README.pt-BR.md)

O Agent Routing Lab é um **harness de cascata de modelos**. Ele executa uma solicitação em vários modelos, em sequência: primeiro um modelo barato, depois uma decisão (aceitar, tentar novamente ou escalar) sob limites explícitos de orçamento, chamadas e tempo. Cada decisão e chamada de modelo é registrada em um rastreamento ordenado.

O projeto fornece o harness, uma fronteira HTTP independente de provedor com proteções de orçamento e dois adaptadores para projetos de roteamento existentes: o caminho nativo do **LLM Routing Engine** e o caminho nativo do **FrugalGPT**. Contas de provedores, credenciais e artefatos treinados não estão incluídos.

**Versão 0.0.1. Leia as [limitações](#limitações-conhecidas) antes de usar os resultados.**

## Requisitos

- Python 3.11 ou mais recente.
- Git, se você executar a partir de um checkout do código-fonte.
- Nenhum pacote de terceiros para o harness principal e o exemplo offline.
- Extras opcionais, somente para os caminhos nativos e os utilitários offline de benchmark (consulte [Extras opcionais](#extras-opcionais)).

## Instalação

A partir do wheel da versão:

```bash
python -m pip install agent_routing_lab-0.0.1-py3-none-any.whl
```

A partir de um checkout do código-fonte (instalação editável, recomendada para executar os scripts):

```bash
git clone https://github.com/oigorbrito/agent-routing-lab.git
cd agent-routing-lab
git checkout v0.0.1
python -m pip install -e .
```

Verifique a instalação:

```bash
python -c "import harness, cascade, deployment, adapters; print('ok')"
```

O ponto de entrada de linha de comando `scripts/run_harness.py` e o executor de testes ficam no checkout do código-fonte, não no wheel. Execute-os a partir da raiz do repositório.

## Início rápido (offline, sem conta e sem custo)

A partir da raiz do repositório:

```bash
python examples/end_to_end/run_example.py --workdir runs/e2e
```

Isso executa duas sessões com modelos simulados locais em 127.0.0.1. Grava memória, rastreamentos e métricas em `runs/e2e`. O código de saída é 0 somente se todas as verificações exibirem `[PASS]`. Não há provedor, credencial ou custo envolvido.

Verifique o projeto inteiro em sua máquina:

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

## Execução com um provedor real (opcional, paga)

As chamadas ao vivo ficam **desabilitadas por padrão**. Elas exigem configuração explícita e uma credencial fornecida por você. O harness nunca lê credenciais de arquivos nem as detecta automaticamente.

### 1. Crie a configuração externa

Crie um arquivo JSON **fora do repositório** (por exemplo, `D:\run\config.json`). Ele não deve conter credenciais. Chaves desconhecidas são recusadas.

```json
{
  "schema": "arl-operational-config-v1",
  "phase2_package_dir": "PATH/TO/validated/phase2-package",
  "embedding_dir": "PATH/TO/provisioned/embedding-snapshot",
  "embedding_manifest": "PATH/TO/routerbench-embedding-manifest.json",
  "task": "The single task text for this run",
  "request_id": "run-0001",
  "engine_max_calls": 1,
  "substitution": {
    "reason": "why a model other than the frozen pair is used",
    "approved_by": "the person who approves the run",
    "authorization_reference": "your authorization reference",
    "scope": "operational-smoke-only"
  },
  "weak":   {"model_id": "MODEL-ID", "endpoint_url": "https://PROVIDER/v1/chat/completions", "input_price_per_million": 0.0, "output_price_per_million": 0.0, "max_output_tokens": 256},
  "strong": {"model_id": "MODEL-ID", "endpoint_url": "https://PROVIDER/v1/chat/completions", "input_price_per_million": 0.0, "output_price_per_million": 0.0, "max_output_tokens": 256}
}
```

Regras aplicadas pelo código:

- O bloco `substitution` é **obrigatório** quando um modelo difere do par congelado da Fase 2 (`mistralai/mistral-7b-chat` e `gpt-4-1106-preview`). Seu `scope` deve ser `operational-smoke-only`. Valores de espaço reservado (`REQUIRED…`, `PENDING…`, `TODO…`) são recusados.
- `endpoint_url` deve usar HTTPS, exceto para endereços de loopback.
- `engine_max_calls` tem valor padrão 2.

### 2. Configure o ambiente

| Variável | Significado | Obrigatória |
|---|---|---|
| `ARL_OPERATIONAL_CONFIG` | Caminho para o arquivo de configuração externo | sim |
| `ROUTING_LIVE_ENABLED` | Deve ser `true` para habilitar chamadas ao vivo | sim |
| `ROUTING_PROVIDER` | `openai-compatible-chat-completions` (o único protocolo compatível) | sim |
| `ROUTING_API_KEY_ENV` | **Nome** da variável que contém a chave, por exemplo `ARL_PROVIDER_API_KEY` | sim |
| `ROUTING_TOTAL_MAX_COST_USD` | Limite agregado de custo de todos os modelos da execução | sim |
| `ROUTING_TOTAL_MAX_CALLS` | Limite agregado de chamadas de todos os modelos da execução | sim |
| `ROUTING_MAX_COST_USD` | Limite de custo por modelo (padrão 0.01) | não |
| `ROUTING_MAX_CALLS` | Limite de chamadas por modelo (padrão 2) | não |
| `ROUTING_REQUEST_TIMEOUT_SECONDS` | Tempo limite por solicitação (padrão 30) | não |

O limite efetivo é o menor valor entre o agregado e o por modelo. Defina a chave somente na sessão que executa o comando. Não a grave em arquivo nem faça commit dela. Remova-a depois.

### 3. Execute uma vez

```bash
export ARL_OPERATIONAL_CONFIG=/secure/path/config.json
export ROUTING_LIVE_ENABLED=true
export ROUTING_PROVIDER=openai-compatible-chat-completions
export ROUTING_API_KEY_ENV=ARL_PROVIDER_API_KEY
export ROUTING_TOTAL_MAX_COST_USD=0.01
export ROUTING_TOTAL_MAX_CALLS=1
read -rs ARL_PROVIDER_API_KEY && export ARL_PROVIDER_API_KEY
PYTHONPATH=.:upstream/llm-routing-engine python scripts/run_harness.py \
  --factory deployment.operational_factory:build_run
unset ARL_PROVIDER_API_KEY
```

O caminho nativo LRE precisa do checkout upstream fixado em `upstream/llm-routing-engine` (commit `0e1bf796e1d9599d33776d5ae5d9f91931df5c88`), dos artefatos treinados e do snapshot de embeddings fixado. Eles **não** estão no pacote. A recuperação está descrita em [RELEASE-ARTIFACTS](docs/RELEASE-ARTIFACTS.md).

A factory valida a configuração, os hashes dos artefatos e o snapshot de embeddings antes de criar qualquer vínculo com provedor. A construção não faz chamadas ao provedor.

## Como ler o resultado

`scripts/run_harness.py` imprime um objeto JSON. Seus campos:

| Campo | Significado |
|---|---|
| `status` | Estado terminal. O vocabulário é fechado: `success`, `failed`, `aborted`, `timeout`, `inconclusive`. A CLI só sai com 0 para `success`. |
| `final_answer` | A resposta aceita ou `null` |
| `total_cost` | Soma dos custos por chamada. Consulte `cost_source` abaixo |
| `elapsed_ms` | Tempo da execução no engine |
| `reason` | Motivo pelo qual a execução chegou ao estado terminal |
| `model_calls[].model_id` | Modelo efetivamente chamado. Cada chamada aparece uma vez |
| `model_calls[].input_tokens`, `output_tokens` | Contagens de tokens informadas ou estimadas para aquela chamada |
| `model_calls[].cost` e `cost_source` | Custo da chamada e sua origem |
| `model_calls[].duration_ms` | Latência da chamada ao provedor |
| `trace` | Eventos ordenados: `decision`, `model_call`, `terminal`. Sem credenciais |
| `trace_scope` | O que o rastreamento cobre. Para o caminho LRE: `engine_decisions_and_model_calls` |

**O custo é uma estimativa, a menos que a origem indique outra coisa.** `cost_source: configured_rate_card_estimate` significa que o custo foi calculado com a tarifa configurada, multiplicada pelos tokens. Isso não é uma fatura do provedor. Confira a cobrança real no faturamento do provedor.

Em uma execução com substituição, os metadados da solicitação registram `model_pair_frozen=false` e o escopo da substituição. Trate essa execução como um teste operacional (consulte as limitações).

## Limitações conhecidas

**Científicas.** Esta versão não faz alegações de validade científica.

- Os artefatos treinados (roteador e verificador LRE, scorers e política FrugalGPT) foram calibrados com os modelos originais `mistralai/mistral-7b-chat` e `gpt-4-1106-preview`. Ambos estão indisponíveis em seus provedores, conforme verificado em 2026-12-04. A calibração não se transfere para outros modelos. Qualquer execução com outro modelo é um teste operacional.
- O harness não avalia a correção das respostas. Uma decisão do verificador é um sinal calibrado, não uma medição de qualidade.
- Não há resultado de benchmark comparativo. O benchmark retido não foi executado.
- Dois itens de auditoria do treinamento da Fase 2 (`calibration.validation_only`, `training.train_only`) permanecem `NOT_VERIFIABLE`, pois nenhum registro retido identifica as linhas lidas durante a execução. Eles não foram promovidos.
- O protótipo de memória (`memory/`) é opcional. Os resultados com fixtures descrevem somente as fixtures.

**Operacionais.**

- Chamadas síncronas ao provedor não podem ser interrompidas enquanto estão em andamento. A proteção aplica tempos limite e orçamentos antes e depois das chamadas, e o adaptador aplica o tempo limite na camada da solicitação.
- As verificações de orçamento usam a tarifa configurada antes da chamada. O provedor pode cobrar de outra forma. Confira a fatura.
- Uma solicitação recusada ainda consome seu espaço de chamada. Novas tentativas não são automáticas.
- Hospedagem, autenticação, limitação de taxa, novas tentativas, monitoramento e SLOs estão fora do escopo desta versão.

## Extras opcionais

```bash
python -m pip install -e ".[benchmark]"   # numpy, pandas: offline benchmark utilities
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[lre]"         # native LRE path: sentence-transformers, transformers
```

O caminho nativo FrugalGPT tem dependências adicionais. Consulte [docs/PHASE2-DEPLOYMENT.md](docs/PHASE2-DEPLOYMENT.md).

## Documentação

- [Arquitetura](docs/ARCHITECTURE.md) e [montagem do harness](docs/HARNESS.md)
- [Engine de cascata](docs/CASCADE-ENGINE.md) e [contrato do adaptador](docs/ADAPTER-CONTRACT.md)
- [Configuração do runtime](docs/RUNTIME-CONFIGURATION.pt-BR.md), [configuração de provedor](docs/PROVIDER-CONFIGURATION.pt-BR.md) e [implantação da Fase 2](docs/PHASE2-DEPLOYMENT.pt-BR.md)
- [Teste smoke offline](docs/SMOKE-TESTING.pt-BR.md), [observabilidade](docs/OBSERVABILITY.pt-BR.md) e [checklist operacional](docs/PRODUCTION-CHECKLIST.pt-BR.md)
- [Registro de execução com provedor ao vivo](docs/BLOCO2-RUN01-RESULT.md)
- [Encerramento científico e limitações](docs/BLOCO3-SCIENTIFIC-CLOSURE.md)
- [Artefatos da versão, recuperação e backup](docs/RELEASE-ARTIFACTS.pt-BR.md)
- [Registro de alterações](CHANGELOG.md)
- [Roadmap operacional](docs/ROADMAP-OPERATOR.pt-BR.md), [política de localização](docs/LOCALIZATION.pt-BR.md) e [backlog pós-versão](docs/BACKLOG-POST-RELEASE.md)

## Desenvolvimento

- Execute os testes com `python -m unittest discover -s tests -v`.
- Execute o harness do repositório com `python scripts/harness.py`.
- Contribuições são bem-vindas por pull requests com CI aprovado. Consulte [CONTRIBUTING.md](CONTRIBUTING.md).

## Licença

Apache License 2.0. Consulte [LICENSE](LICENSE), [NOTICE](NOTICE) e [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Segurança

Para relatar uma vulnerabilidade, consulte [SECURITY.md](SECURITY.md).
