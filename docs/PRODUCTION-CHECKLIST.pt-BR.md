# Checklist de prontidão para produção

[English](PRODUCTION-CHECKLIST.md) | [Português (Brasil)](PRODUCTION-CHECKLIST.pt-BR.md)

**Finalidade:** um gate, não uma promessa. Cada item tem um status. Um item só é marcado como concluído quando um teste ou uma verificação reproduzível documentada o sustenta. Nada aqui afirma que o harness está pronto para produção.

**Legenda de status**

- **DONE (tested):** implementado e coberto por um teste que falharia se o comportamento regredisse.
- **PARTIAL:** implementado para um caso limitado. A lacuna está descrita.
- **OPEN:** não implementado.
- **BLOCKED (external):** depende de decisão, recurso ou autorização externa ao repositório.

## Execução e correção

| Item | Status | Evidência / lacuna |
|---|---|---|
| Timeout por chamada aplicado durante a chamada | DONE (tested) | `cascade/guard.py`; `tests/test_runtime_closure.py`; resultados tardios descartados. |
| Cancelamento impede novo trabalho e espera por chamadas em andamento | DONE (tested) | Teste no nível de rede: nenhuma solicitação chega ao simulador após cancelamento. |
| Orçamento de tempo da execução inteira | DONE (tested) | `max_elapsed_ms`; interrompe chamadas em andamento. |
| Orçamento de custo com custos desconhecidos | DONE (tested) | Custo desconhecido ou não informado encerra a execução como `inconclusive`. Requer uma estimativa do modelo para ser aplicado. |
| Novas tentativas e escalonamentos contabilizados nos orçamentos | DONE (tested) | Novas tentativas são chamadas; `max_calls` e `max_depth` são verificados antes de cada chamada. |
| Vocabulário terminal fechado | DONE (tested) | `TERMINAL_STATUSES`; cada execução termina em um dos cinco estados. |
| Chamada de modelo falha tem custo desconhecido, não zero | DONE (tested) | Encontrado durante teste smoke e corrigido no engine; testes de regressão em dois pontos. |
| Exceções de adaptador reportadas uniformemente | DONE (tested) | Exceções de modelo, estratégia e adaptador viram `failed` nos dois caminhos. |
| Concorrência nos limites do orçamento | DONE (tested, small) | 16 execuções do engine e 12 execuções HTTP. Não é teste de carga. |
| Recuperação após interrupção do provedor | DONE (tested, simulated) | Provedor interrompe no meio de um escalonamento; a próxima execução tem sucesso; sem vazamento de threads. |

## Adaptadores e provedores

| Item | Status | Evidência / lacuna |
|---|---|---|
| Adaptador genérico de modelo HTTP | DONE (tested against a simulator) | `adapters/http_model.py`; 29 testes. |
| Adaptador de provedor real | BLOCKED (external) | Nenhum provedor selecionado. Consulte `docs/PROVIDER-CONFIGURATION.pt-BR.md`. |
| Compatibilidade do contrato de solicitação/resposta com algum provedor real | OPEN | Não verificada em serviço real. |
| Relato de custo por provedor real | OPEN | O adaptador lê um campo `cost`. Não há tabela de preços nem reconciliação com fatura. |
| Preços e contabilização de tokens | OPEN | Tokens são registrados quando informados pela resposta. Tokens de embeddings não são medidos. |

## Observabilidade

| Item | Status | Evidência / lacuna |
|---|---|---|
| Rastreamento estruturado por execução | DONE (tested) | `observability/recorder.py`; decisões, novas tentativas, escalonamentos, chamadas e falhas. |
| Persistência e integridade do rastreamento | DONE (tested) | `SqliteRunStore`; `verify_trace`; sobrevive à reabertura. |
| Redação antes do armazenamento | DONE (tested, pattern-based) | Segredos, e-mail, CPF e números semelhantes a cartões. Formatos desconhecidos não são detectados. |
| Métricas: sucesso, falha, escalonamento, chamadas, custo, tokens, latência | DONE (tested) | `compute_metrics`; taxas são `null` sem dados. |
| Exportação | DONE (tested) | JSONL determinístico. |
| Política de retenção e exclusão de rastreamentos | OPEN | O armazenamento cresce sem limite. |
| Monitoramento e alertas | OPEN | Sem exportação de métricas para sistema externo, painéis ou alertas. |

## Memória

| Item | Status | Evidência / lacuna |
|---|---|---|
| Interface de memória substituível | DONE (tested) | `memory/interface.py`; estratégias de recuperação dependem somente do protocolo. |
| Proveniência, escopo, TTL, supersessão e exclusão lógica | DONE (tested) | 46 métodos de teste entre armazenamento, sessões, estratégias e avaliação; verificado por mutação. |
| Comportamento entre sessões | DONE (tested) | Banco em arquivo reaberto entre conexões. |
| Uso padrão pelo runtime | NOT ADOPTED | Somente opt-in. Um teste verifica que o runtime não o importa. |
| Migração de memória existente | BLOCKED (external) | Não há baseline de memória existente no repositório. Migração exige sessões realistas e evidências. |
| Qualidade de recuperação em sessões reais | OPEN | Medida somente com fixtures sintéticas. Os embeddings das fixtures codificam apenas o tópico. |
| Custo de tokens de embedding | OPEN | Não medido. |

## Segurança e privacidade

| Item | Status | Evidência / lacuna |
|---|---|---|
| Nenhuma credencial no repositório | DONE (checked) | Nenhuma referência a segredo na CI obrigatória. Exemplos usam placeholders. |
| Chaves de API fora de logs, `repr` e erros | DONE (tested) | Testes do adaptador HTTP. |
| Recusa de URLs de endpoint inseguras | DONE (tested) | Credenciais embutidas, query strings e esquemas não HTTP. |
| Texto da tarefa não armazenado nos rastreamentos | DONE (tested) | Somente o digest SHA-256 e o tamanho são armazenados. |
| Modelo de ameaças | OPEN | Não há modelo de ameaças escrito. |
| Revisão de segurança por terceiro | OPEN | Não realizada. |
| Gestão de segredos na implantação | OPEN | O adaptador recebe uma string. A implantação não está definida. |
| Cobertura de redação | PARTIAL | Baseada em padrões. Formatos de segredo desconhecidos passam sem alteração. |

## Integridade de dados e avaliação

| Item | Status | Evidência / lacuna |
|---|---|---|
| Pacote de artefatos Fase 2 validado | DONE (validator run on one package) | Execução 47152552477, verificada por `validate_phase2_artifacts`. A auditoria somente de leitura está na PR #48, não nesta PR. |
| Identidade de linhas de runtime da Fase 2 | BLOCKED (evidence) | `NOT_VERIFIABLE` até o log de treinamento ser arquivado. |
| Isolamento dos dados retidos | PARTIAL | Runtime, memória e testes de integração não leem dados retidos. Auditoria e avaliador comparativo, que recusam nomes retidos, estão nas PRs #48 e #47. Exposição residual da CI é descrita na PR #48. |
| Avaliador comparativo | NOT INTEGRATED (PR #47) | Testado com fixtures sintéticas na PR #47. Nenhuma execução de benchmark. |
| Gate de benchmark | BLOCKED (decision) | NO-GO. Consulte `docs/BENCHMARK-PREPARATION.md`. |

## Operações e entrega

| Item | Status | Evidência / lacuna |
|---|---|---|
| Um comando smoke offline | DONE (tested) | `python scripts/smoke_integration.py` ou `make smoke`. |
| Exemplo ponta a ponta | DONE (tested) | `examples/end_to_end/run_example.py`. |
| Configuração documentada | DONE | `docs/RUNTIME-CONFIGURATION.pt-BR.md`. |
| Empacotamento e instalação | OPEN | Sem metadados de pacote, instalador ou container. |
| Versionamento e processo de release | OPEN | Sem disciplina de tags ou changelog além do histórico de PRs. |
| Runbooks | OPEN | Nenhum escrito para operadores. |
| Resposta a incidentes | OPEN | Nenhuma definida. |
| Testes de carga e soak | OPEN | Não realizados. |
| Backup e restauração dos armazenamentos de rastreamento e memória | OPEN | Somente arquivos SQLite. Sem procedimento. |
| Seleção de licença | BLOCKED (decision) | Lacuna `OSPS-LE-03.01` reportada por `scripts/harness.py`. |
| Integração contínua | DONE | Checks obrigatórios executam em pull requests. Algumas PRs tiveram início atrasado; consulte `docs/MATURITY-REPORT.md`. |

## Decisão do gate

**Não está pronto para produção.** Dezesseis itens estão OPEN e cinco estão BLOCKED por decisões ou evidências externas. Os itens marcados DONE foram verificados com simuladores e fixtures sintéticas, não com serviços reais.
