# Observabilidade e persistência

[English](OBSERVABILITY.md) | [Português (Brasil)](OBSERVABILITY.pt-BR.md)

**Status:** implementado com testes offline. O armazenamento é SQLite local, da biblioteca padrão do Python. Não é necessário serviço externo, API paga ou credencial.

## Início rápido

```python
from cascade.contracts import RunRequest
from observability import SqliteRunStore, compute_metrics, observed_run

store = SqliteRunStore("traces.sqlite")          # or ":memory:"
result, run_id = observed_run(models, strategy, RunRequest(...), store)
print(store.verify_trace(run_id))                # [] when the trace is consistent
print(compute_metrics(store))
with open("traces.jsonl", "w", encoding="utf-8", newline="\n") as out:
    store.export_jsonl(out)
```

`observed_run` envolve os modelos e a estratégia, executa o `CascadeEngine` sem modificá-lo e persiste um rastreamento. O comportamento do engine permanece inalterado.

## Identificadores e correlação

- `run_id`: 32 caracteres hexadecimais (UUID4) por padrão ou fornecido pelo chamador.
- `call_id`: `"<run_id>:<ordinal>"`, em que `ordinal` conta as tentativas de chamada de modelo na execução, a partir de 1.
- Cada evento contém `run_id` e `seq`. `seq` é contíguo a partir de 1 dentro de uma execução.
- `call_started` e `call_returned`/`call_failed` compartilham o mesmo `call_id`.

## Formato dos eventos

Cada evento é armazenado como uma linha e exportado como um objeto JSON:

| Campo | Significado |
|---|---|
| `run_id`, `seq`, `kind`, `ts` | Identidade, ordem na execução, tipo e timestamp UTC. |
| `call_id`, `model_id` | Campos de correlação presentes quando o evento trata de chamada ou modelo. |
| `payload` | Campos redigidos específicos do tipo de evento (abaixo). |

| `kind` | Payload |
|---|---|
| `run_started` | `request_id`, `weak_model_id`, `strong_model_id`, `max_calls`, `max_depth`, `max_cost`, `max_elapsed_ms`, `metadata`. O texto da tarefa não é incluído. |
| `decision` | `action` (`Call`, `Retry`, `Accept` ou `Abort`), `model_id`, `reason`. |
| `retry` | `model_id`, `reason`. Emitido além de `decision`. |
| `escalation` | `from_model_id`, `to_model_id`. Emitido quando uma chamada do nível forte sucede uma tentativa do nível fraco. |
| `call_started` | `ordinal`, `tier`, `estimated_cost`. |
| `call_returned` | `ordinal`, `provider_cost`, `cost_source`, `duration_ms`, `output_preview` (redigido, no máximo 2000 caracteres). |
| `call_failed` | `ordinal`, `error_type`, `error_message` (redigido), `duration_ms`. |
| `strategy_failed` | `error_type`, `error_message` (redigido). |
| `run_finished` | `status`. É sempre o último evento de uma execução completa. |

Estados terminais do engine são registrados conforme retornados pelo engine. O campo `status` pode ser `completed` ou `budget_exhausted` na `main` atual, ou o vocabulário fechado `success`, `failed`, `aborted`, `timeout` e `inconclusive` quando a alteração runtime-closure for integrada. As métricas aceitam `success` e `completed` como sucesso.

## Custos estimados e informados pelo provedor são mantidos separados

| Campo | Origem | Quando é `null` |
|---|---|---|
| `estimated_cost` (por chamada) | `estimated_cost` do modelo antes da chamada | O modelo não tem estimativa |
| `provider_cost` (por chamada) | `cost` na resposta do modelo | O provedor não informou |
| `cost_source` | `cost_source` na resposta | Nunca é `null` para uma chamada retornada |
| `total_cost` (por execução) | Total informado pelo provedor ao engine | Alguma chamada teve custo desconhecido ou falhou |
| `estimated_total_cost` (por execução) | Soma das estimativas de chamadas | Alguma chamada tentada não tinha estimativa |

O custo de uma chamada falha ou inválida é **desconhecido**, não zero, pois o provedor ainda pode ter cobrado. O engine agora informa `total_cost = None` para essa execução. Este defeito foi encontrado ao criar esta camada: antes uma chamada falha era informada como custo zero conhecido.

## Tokens

Os tokens vêm da resposta do modelo. O contrato de modelo define contagens ausentes como `0`, indistinguíveis de zero real. Portanto, uma chamada só registra tokens quando pelo menos uma contagem é diferente de zero; caso contrário, são `null`. Totais da execução só são registrados quando todas as chamadas retornadas têm contagens; caso contrário, ficam `null`. Nenhum valor de token é inventado.

## Latência

- `duration_ms` por chamada: medido pelo recorder em torno de `generate()`, com o relógio monotônico injetado.
- Latência da execução (`elapsed_ms`): medida pelo recorder em torno de `engine.run()`, com o mesmo relógio. Não usa o temporizador interno do engine, permitindo fixtures reproduzíveis.

## Redação

Todo texto é redigido antes de ser armazenado, tanto pelo recorder quanto novamente pelo store. Os padrões cobrem:

- blocos de chave privada;
- atribuições `api_key`, `secret`, `token`, `password`, `passwd`, `pwd` e `access_key` nos formatos `=` e `:`;
- tokens `Bearer`, chaves dos estilos `sk-`, `AKIA` e `ghp_`, e JWTs;
- endereços de e-mail, CPFs brasileiros e números semelhantes a cartões de pagamento.

Chaves de mapas cujos nomes se parecem com credenciais (`api_key`, `authorization`, `password`, `private_key` e semelhantes) têm seus valores substituídos independentemente do conteúdo. O texto da tarefa nunca é armazenado: somente seu digest SHA-256 e tamanho. A redação é conservadora: remove formatos reconhecíveis, não texto arbitrário. Chamadores com outros formatos sensíveis podem passar padrões adicionais a `redact_text`.

## Persistência e recuperação

- `SqliteRunStore` acrescenta cada evento em sua própria transação. Uma falha deixa um rastreamento parcial legível.
- `trace_state` da execução é `open` durante a gravação, `complete` quando finalizada e `interrupted` somente após chamada explícita a `recover_interrupted()`. Execuções abertas nunca são reclassificadas automaticamente, pois outro processo ativo ainda pode ser seu proprietário.
- Não se pode acrescentar eventos a uma execução completa ou interrompida.
- `verify_trace(run_id)` retorna problemas de integridade encontrados: sequência não contígua, registros de chamadas que não correspondem a eventos `call_started`, execução completa sem `run_finished`, ou execução aberta/interrompida.
- A versão do schema é verificada ao abrir. Um banco com versão desconhecida é recusado.
- O store implementa uma interface pequena (`begin_run`, `append_event`, `record_call`, `finish_run`, `runs`, `events`, `calls`, `export_jsonl`). Outro backend pode substituí-lo sem alterar o recorder.

## Resultados tardios

Uma chamada de modelo pode terminar depois que a execução foi finalizada, por exemplo quando um timeout a abandona. O resultado é descartado e contabilizado em `late_events_discarded`; nunca aparece no rastreamento. O ledger mantém essa chamada como `not_returned`.

## Exportação

`export_jsonl` grava um objeto JSON por linha, nesta ordem: registro `run`, depois registros `call` daquela execução e, em seguida, registros `event`. As chaves são ordenadas e a saída usa UTF-8 e LF. O mesmo store sempre exporta os mesmos bytes, inclusive depois que o banco é reaberto.

Cada linha contém o campo `type`: `run`, `call` ou `event`.

## Métricas

`compute_metrics(store)` usa execuções completas para todas as taxas e médias:

| Métrica | Definição |
|---|---|
| `total_runs` | Execuções completas. `open_runs` e `interrupted_runs` são informadas separadamente. |
| `success_rate`, `failure_rate` | Parcela de execuções completas cujo status é sucesso ou falha. |
| `escalation_rate` | Parcela de execuções completas com pelo menos um escalonamento. |
| `attempted_calls_per_run` | Média de tentativas de chamadas de modelo por execução, inclusive chamadas sem retorno. |
| `provider_cost_per_run` | Média do total informado pelo provedor, entre execuções em que é conhecido (`provider_cost_known_runs`). |
| `estimated_cost_per_run` | Média do total estimado entre execuções em que é conhecido (`estimated_cost_known_runs`). |
| `tokens_per_run` | Média de tokens de entrada mais saída quando ambos são conhecidos (`tokens_known_runs`). |
| `mean_run_latency_ms` | Latência média entre execuções em que é conhecida (`latency_known_runs`). |
| `per_model` | Por modelo: tentativas, chamadas retornadas e cronometradas, e duração média da chamada. |

Uma taxa sem execuções completas é `null`, não zero.

## Exemplo

`examples/observability/` contém uma amostra reproduzível:

- `generate_sample.py` cria três execuções com identificadores e relógios fixos: sucesso com escalonamento, erro do provedor cuja mensagem contém credencial e parada por orçamento.
- `sample_trace.jsonl` é a exportação.
- `sample_metrics.json` contém as métricas.

`tests/test_observability_example.py` regenera ambos os arquivos e os compara byte a byte. Também verifica que a amostra não contém segredo bruto nem dados pessoais.

Regere com:

```
python examples/observability/generate_sample.py
```

## Limitações

- **Sem chamadas canceladas ou com timeout na `main`.** Esses resultados vêm da alteração runtime-closure. O caminho `not_returned` é testado diretamente no ledger; seu comportamento ponta a ponta depende da integração da alteração runtime.
- **Redação baseada em padrões.** Formatos incomuns de segredo não são detectados. Trate o rastreamento como sensível mesmo após a redação.
- **Tokens ambíguos em zero.** Um zero real é registrado como desconhecido.
- **Excesso de custo não detectado antes da chamada.** O rastreamento mostra custos reais depois de cada chamada.
- **Não há suporte a recorders concorrentes na mesma execução.** Concorrência entre execuções distintas não foi testada.
- **Sem política de retenção.** O store cresce sem limite. Excluir ou arquivar execuções antigas cabe ao operador.
- **O caminho nativo FrugalGPT não é rastreado.** Suas decisões internas não são observáveis pelo engine. O escopo de rastreamento próprio do runtime documenta essa limitação.
