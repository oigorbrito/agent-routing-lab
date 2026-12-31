# Configuração do runtime

[English](RUNTIME-CONFIGURATION.md) | [Português (Brasil)](RUNTIME-CONFIGURATION.pt-BR.md)

Este documento descreve como montar e executar o harness. Abrange somente o que o repositório executa e testa atualmente. Provedores reais são documentados separadamente em `docs/PROVIDER-CONFIGURATION.md` e **não são ativados por padrão**.

## Componentes e padrões

| Componente | Onde é configurado | Padrão | Ativo por padrão? |
|---|---|---|---|
| Cascade engine | `RunRequest`, `CascadeEngine(models, strategy)` | sem timeout; sem orçamento além de `max_calls=2`, `max_depth=2` | Sim, quando você o instancia |
| Limites de tempo por chamada e por execução | `RunRequest.call_timeout_ms`, `RunRequest.max_elapsed_ms` | `None` (sem limite) | Não |
| Limite de custo | `RunRequest.max_cost` | `None` (sem limite). Requer uma estimativa do modelo para ser aplicado. | Não |
| Cancelamento | `CancellationToken`, passado a `run(request, cancel=...)` | não cancelado | Não |
| Adaptador HTTP de modelo | `adapters.http_model.HttpModelConfig` | timeout de 5 s por tentativa, 20 s no total, 3 tentativas | Somente quando você o instancia |
| Persistência de rastreamento | `observability.SqliteRunStore`, `observed_run(...)` | não registrado | Não |
| Métricas | `observability.compute_metrics(store)` | não calculadas | Não |
| Memória governada | `memory.SQLiteEkvMemory`, `memory.LexicalRetriever` | não utilizada | **Não. Somente opt-in.** |
| Caminho nativo FrugalGPT | `harness.runtime.HarnessRuntime`, `NativeFrugalGPTBinding` | não configurado | Não |
| Caminho LRE | `HarnessRuntime`, `LREBindings` | não configurado | Não |

## Limites da solicitação

`RunRequest` valida seus próprios campos ao ser criado. Um limite negativo ou não finito é recusado.

| Campo | Significado | Aplicação |
|---|---|---|
| `max_calls` | Chamadas de modelo, incluindo novas tentativas e escalonamentos | Antes de cada chamada |
| `max_depth` | Profundidade da cascata | Antes de cada chamada |
| `max_cost` | Custo total, comparado à estimativa do modelo antes da chamada e ao custo informado depois dela | Antes e depois de cada chamada. Um custo informado desconhecido encerra a execução como `inconclusive`. |
| `max_elapsed_ms` | Tempo total da execução | Entre chamadas e como limite de cada chamada |
| `call_timeout_ms` | Cada chamada de modelo | Durante cada chamada. Um resultado tardio é descartado. |

Os estados terminais são `success`, `failed`, `aborted`, `timeout` e `inconclusive`. Seus significados estão em `docs/RUNTIME-CLOSURE.md`.

## Montagem mínima

```python
from cascade.contracts import RunRequest
from cascade.engine import CascadeEngine
from cascade.strategies import WeakFirstStrategy
from observability import SqliteRunStore, observed_run

models = {"weak-id": weak_model, "strong-id": strong_model}    # any object with model_id, estimated_cost, generate()
strategy = WeakFirstStrategy(verifier=lambda task, answer: is_acceptable(answer))
request = RunRequest(task="...", weak_model_id="weak-id", strong_model_id="strong-id",
                     max_calls=4, max_depth=2, max_cost=0.50, max_elapsed_ms=30_000, call_timeout_ms=10_000)

store = SqliteRunStore("traces.sqlite")      # use a new file per workload; a reused run_id raises an integrity error
result, run_id = observed_run(models, strategy, request, store)
store.close()
```

`verifier` é a regra de aceitação do chamador. O harness não avalia respostas; um verificador que sempre aceita faz todas as execuções terminarem em `success` na primeira chamada.

## Escopo das garantias

- Os limites e estados terminais são garantias do cascade engine em relação aos objetos de modelo que chama. São testados com simuladores, não com serviços reais.
- Persistência e integridade do rastreamento são garantias de `SqliteRunStore` e `observed_run`. O armazenamento é local e permite um único escritor.
- O módulo de memória é um componente separado e opt-in. Nada no runtime o importa. Um teste verifica que runtime e engine não importam `memory`.

## O que não é configurado aqui

- Credenciais, endpoints e preços de provedores. Eles pertencem à configuração de implantação do chamador; consulte `docs/PROVIDER-CONFIGURATION.md`.
- Política de novas tentativas para os caminhos nativos FrugalGPT e LRE. Esses caminhos pertencem aos respectivos projetos upstream.
- Destinos, retenção e rotação de logs. O armazenamento de rastreamentos mantém o que for gravado em seu arquivo.
