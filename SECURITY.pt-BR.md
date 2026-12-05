# Política de segurança

[English](SECURITY.md) | [Português (Brasil)](SECURITY.pt-BR.md)

## Relato de vulnerabilidade

**Não** relate suspeitas de vulnerabilidade em uma issue pública.

**STATUS: PRIVATE_REPORTING_CHANNEL_NOT_CONFIGURED**

Antes de o projeto ter como alvo o nível 2 da OSPS ou distribuir software a usuários, configure um mecanismo privado para relato de vulnerabilidades (por exemplo, o relato privado de vulnerabilidades do GitHub ou um contato de segurança dedicado) e substitua este marcador pelo procedimento exato.

## Versões com suporte

**Status da release: RELEASED — v0.0.1** (publicada em 2026-12-04, tag `v0.0.1`; consulte [`docs/RELEASE.md`](docs/RELEASE.md)).

O repositório é mantido sob melhores esforços. Não há compromisso de suporte, objetivo de nível de serviço nem cronograma de atualizações de segurança para a v0.0.1 além do acompanhamento de issues do próprio repositório. Consulte o [escopo de suporte da release](docs/RELEASE.md#support-scope) e o [escopo de atualizações de segurança](docs/RELEASE.md#security-update-scope).

## Release, situação científica e produção são coisas distintas

Publicar uma release registra uma distribuição de software; isso não estabelece validade científica, não eleva o nível-alvo OSPS e não indica implantação em produção. O estado do projeto registra nível-alvo OSPS 1 e `production_deployed=false` (`policy/project-state.json`). Esta release não alega validade científica; o benchmark comparativo não foi executado e os dois itens de auditoria da Fase 2 continuam `NOT_VERIFIABLE` (consulte [`README.md`](README.md#known-limitations) e [`docs/ROADMAP.md`](docs/ROADMAP.md)). O indicador de implantação em produção é falso; consulte [`docs/PRODUCTION-CHECKLIST.pt-BR.md`](docs/PRODUCTION-CHECKLIST.pt-BR.md) para as lacunas operacionais.
