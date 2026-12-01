# Roadmap — Agent Routing Lab

## Objetivo

Evoluir o Agent Routing Lab de um harness de adapters isolados para uma plataforma reproduzível de avaliação comparativa de políticas de roteamento de LLMs.

O roadmap prioriza validade experimental, evidência executável e rastreabilidade. Não tratar integração técnica como prova de superioridade de uma política.

## Estado atual

- [x] Contrato comum de adapters e validação de conformidade.
- [x] Bridge JSON sobre stdio com processo isolado por avaliação.
- [x] Adapter FrugalGPT para a operação nativa `LLMChain.predict`, sobre respostas e scores pré-computados.
- [x] Adapter LLM Routing Engine para os gates nativos de router e verifier, sobre embeddings pré-computados.
- [x] Revisões documentadas dos limites de cada integração e dos commits upstream fixados.
- [x] Gate metodológico documentado em [Comparative evaluation](docs/COMPARATIVE-EVALUATION.md).
- [ ] Benchmark head-to-head válido: bloqueado até existir pipeline de treino/calibração e entradas de decisão comparáveis.
- [ ] Execução RouterBench completa, com métricas medidas pelo harness e artefatos reproduzíveis.

## Princípios de execução

1. **Sem vazamento de dados:** labels e custos observados são resultados para avaliação, nunca entradas de decisão no split de teste.
2. **Mesmo teste para todos:** todas as políticas comparadas recebem os mesmos IDs, respostas candidatas e resultados observados.
3. **Separação de dados:** treino, validação e teste são disjuntos; thresholds são congelados antes do teste.
4. **Evidência antes de alegações:** distinguir métricas upstream, testes de integração, replay simulado e medições reais.
5. **Reprodutibilidade:** registrar commits upstream, versões, seeds, manifestos de split, hashes de artefatos e configurações.
6. **Escopo explícito:** não alegar integração de runtime, treinamento ou chamadas a provedores quando o adapter executa somente o ponto de decisão.

## Fase 1 — Estabilizar a fundação

**Objetivo:** garantir que o harness e os adapters sejam confiáveis antes de ampliar o benchmark.

- [ ] Manter contrato e testes de conformidade como gate obrigatório para todo adapter.
- [ ] Validar isolamento de processo, timeout, encerramento e tratamento de saída inválida.
- [ ] Tornar explícitos no manifesto os capabilities, limitações e dependências de cada adapter.
- [ ] Fixar versões de Python e dependências de CI; instalar as dependências upstream exigidas por cada teste de integração.
- [ ] Garantir que CI execute testes locais e integrações nativas pinadas sem credenciais de provedores.
- [ ] Documentar comandos locais equivalentes aos jobs de CI.

**Critérios de saída**
- Suite local e todos os jobs obrigatórios de CI passam em um commit limpo.
- Falhas de dependência são detectadas antes da execução do benchmark.
- Cada adapter declara precisamente o que executa e o que não executa.

## Fase 2 — Construir o dataset comparável

**Objetivo:** criar uma única fonte de verdade para a avaliação das políticas.

- [ ] Definir schema versionado para query, ID imutável, split, respostas weak/strong, qualidade observada e custo observado.
- [ ] Importar ou preparar corpus RouterBench sem perder IDs nem proveniência.
- [ ] Criar manifesto determinístico de train/validation/test, com seed e hashes.
- [ ] Validar ausência de duplicatas e interseção entre splits.
- [ ] Criar validações que impeçam labels ou custos observados de entrarem nos campos de decisão.
- [ ] Registrar proveniência e limitações dos dados, inclusive quando custos ou latências forem estimados.

**Critérios de saída**
- Dataset e splits reproduzíveis por comando.
- Testes provam que os splits são disjuntos e que os IDs são estáveis.
- Schema diferencia inequivocamente features de decisão e resultados observados.

## Fase 3 — Completar os sinais de decisão de cada política

**Objetivo:** produzir features válidas para cada algoritmo sem usar resultados do teste.

### FrugalGPT
- [ ] Integrar ou reproduzir de forma fiel o treinamento do scorer por modelo usando somente o split de treino.
- [ ] Gerar scores preditivos para validation e test com checkpoints congelados.
- [ ] Registrar checkpoint, tokenizer, versão upstream e proveniência dos scores.
- [ ] Calibrar a cadeia e thresholds somente em validation.

### LLM Routing Engine
- [ ] Gerar embeddings de query e resposta fraca com modelo e revisão fixados.
- [ ] Treinar router e verifier somente no split de treino, ou validar formalmente o uso dos artefatos upstream existentes.
- [ ] Calibrar alpha e tau somente em validation.
- [ ] Registrar hashes dos modelos de embedding e dos artefatos do router/verifier.

**Critérios de saída**
- Ambos os adapters recebem features geradas sem acesso aos resultados observados de validation/test.
- Todos os artefatos e configurações são congelados antes da avaliação final.
- Nenhum score de qualidade observado é usado como score preditivo do FrugalGPT.

## Fase 4 — Implementar avaliação head-to-head

**Objetivo:** comparar as políticas sobre exatamente as mesmas decisões e resultados.

- [ ] Implementar runner que execute os dois adapters sobre os mesmos IDs do split de teste.
- [ ] Implementar contabilidade de custo por query, incluindo custo weak + strong quando houver escalonamento.
- [ ] Medir qualidade média, custo médio por query, fração de chamadas strong e taxa de escalonamento.
- [ ] Calcular fronteira de Pareto qualidade/custo.
- [ ] Incluir baselines always-weak, always-strong, random e oracle; identificar oracle apenas como limite superior não implantável.
- [ ] Rejeitar execução se IDs, respostas candidatas, labels, custos ou manifesto de split divergirem.
- [ ] Separar latência medida de latência simulada; replay em cache não mede latência de provedores.
- [ ] Exportar resultados brutos por query e resumo agregado em formatos versionados.

**Critérios de saída**
- Avaliação usa o mesmo conjunto de teste e as mesmas observações para todas as políticas.
- Testes automatizados cobrem vazamento, escalonamento e contabilidade de custo.
- Relatório pode ser reconstruído a partir dos artefatos armazenados.

## Fase 5 — Reprodutibilidade e publicação

**Objetivo:** tornar resultados auditáveis e evitar regressões metodológicas.

- [ ] Criar comando único para executar preparação, validação e avaliação.
- [ ] Persistir manifesto, configurações, hashes, logs, resultados por query e resumo.
- [ ] Publicar relatório com metodologia, limitações, intervalos de incerteza e resultados negativos.
- [ ] Adicionar CI leve para fixtures determinísticas e validação de schema.
- [ ] Manter benchmark completo como execução manual ou agendada, com limites explícitos de custo e tempo.
- [ ] Definir política de atualização de commits upstream e revalidação dos adapters.

**Critérios de saída**
- Um terceiro consegue reproduzir o resultado seguindo apenas a documentação e usando os artefatos versionados.
- Nenhuma métrica upstream é apresentada como resultado medido pelo laboratório.
- Mudanças em dataset, split, scorer ou política invalidam explicitamente comparações anteriores.

## Ordem recomendada

| Prioridade | Entrega | Bloqueia |
|---|---|---|
| P0 | Fundação e CI estáveis | Toda execução confiável |
| P0 | Dataset e splits sem vazamento | Treino e avaliação |
| P1 | Scorer FrugalGPT e features LRE | Comparação justa |
| P1 | Calibração isolada em validation | Teste final |
| P1 | Runner e métricas head-to-head | Ranking comparativo |
| P2 | Relatórios e reprodução ponta a ponta | Publicação |
| P2 | Novos adapters e políticas | Expansão do laboratório |

## Gate de benchmark comparativo

O benchmark só pode ser declarado **GO** quando todas as condições abaixo forem verificadas:

- [ ] Dataset compartilhado contém as respostas candidatas e os resultados observados.
- [ ] Features de decisão são produzidas por artefatos treinados sem labels de validation/test.
- [ ] Treino, validação e teste são disjuntos e reproduzíveis.
- [ ] Políticas e thresholds estão congelados antes do teste.
- [ ] Ambas as políticas executam sobre os mesmos IDs de teste.
- [ ] Custos de escalonamento são contabilizados corretamente.
- [ ] Avaliador impede que labels/custos observados influenciem decisões.
- [ ] Artefatos, hashes, commits e resultados por query são preservados.

Até esse gate ser satisfeito, o status oficial permanece **NO-GO para ranking de qualidade/custo**. Isso não invalida os adapters já testados; limita apenas as conclusões que os dados atuais permitem.
