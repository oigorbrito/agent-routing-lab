# Roadmap para operadores

[English](ROADMAP-OPERATOR.md) | [Português (Brasil)](ROADMAP-OPERATOR.pt-BR.md)

Este é um guia, voltado ao operador, da sequência de entrega do projeto. O registro completo de planejamento, incluindo evidências e snapshots históricos de status, está em [ROADMAP.md](ROADMAP.md) e atualmente existe somente em inglês; consulte a [política de localização](LOCALIZATION.pt-BR.md).

## Sequência de entrega

1. **Fase 1 — montagem do harness:** concluída para o escopo inicial com suporte. O runtime fornece o caminho genérico de cascata e caminhos nativos separados para LRE e FrugalGPT. Consulte [Montagem do Harness](HARNESS.md), [Arquitetura](ARCHITECTURE.md) e [Configuração do Runtime](RUNTIME-CONFIGURATION.pt-BR.md).
2. **Fase 2 — preparação de treinamento/artefatos:** preparar, validar, provisionar e preservar artefatos treinados com proveniência. Use o [guia de implantação da Fase 2](PHASE2-DEPLOYMENT.pt-BR.md) somente com o pacote validado e revisões upstream fixadas. Registros de treinamento e proveniência dos artefatos permanecem em seus arquivos de evidência originais.
3. **Fase 3 — avaliação comparativa:** sujeita a um gate separado. Não acesse entradas retidas, execute inferência sobre elas, calcule métricas de benchmark nem alegue uma comparação até que os artefatos exigidos da Fase 2 e a configuração de avaliação estejam validados/congelados e haja autorização explícita. Consulte [Avaliação Comparativa](COMPARATIVE-EVALUATION.md) e [Preparação do Benchmark](BENCHMARK-PREPARATION.md).

## Limites para operadores

- Uma instalação ou verificação smoke bem-sucedida comprova somente o comportamento coberto por essa verificação. Não comprova qualidade dos modelos nem prontidão para produção.
- Mantenha chamadas a provedores reais desabilitadas, a menos que sejam configuradas deliberadamente e autorizadas explicitamente para o provedor e orçamento escolhidos. Consulte [Configuração de Provedores](PROVIDER-CONFIGURATION.pt-BR.md) e [Plano de Teste de Provedores ao Vivo](LIVE-PROVIDER-TEST-PLAN.md).
- Trate evidência desconhecida ou desatualizada como desconhecida. Não promova `NOT_VERIFIABLE` nem outros achados não resolvidos para aprovado.
- Preserve algoritmos upstream, identificadores técnicos, artefatos, partições de dados, hashes e registros de evidências.
- O roadmap completo é a fonte para status detalhado e evidências históricas. Este guia resume a sequência operacional e não substitui aquele registro.
