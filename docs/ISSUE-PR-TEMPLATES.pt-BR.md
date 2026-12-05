# Templates de issues e pull requests

[English](ISSUE-PR-TEMPLATES.md) | [Português (Brasil)](ISSUE-PR-TEMPLATES.pt-BR.md)

O repositório inclui um formulário de relato de bug, um formulário de solicitação de funcionalidade/alteração e um template de pull request em `.github/`. Eles pedem evidências observáveis, etapas de reprodução, critérios de aceitação, resultados de verificação, impacto em maturidade/release e confirmação de que nenhuma credencial foi commitada.

Os formulários de issue (`.github/ISSUE_TEMPLATE/*.yml`) e o template de pull request são consumidos pelo GitHub como arquivos de interface/configuração. Seus rótulos e instruções visíveis são bilíngues; chaves, IDs de campo, schema, validação e comportamento foram preservados. Operadores podem preencher os relatos em qualquer um dos idiomas.

Em futuras alterações, atualize o texto visível em inglês e português brasileiro ao mesmo tempo. Não altere IDs dos campos, chaves YAML, regras de validação, campos obrigatórios, rótulos usados por máquina ou URLs de contato ao traduzir. Mantenha inalteradas a regra de evidência `IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED` e a lista de resultados `PASS`, `GAP`, `UNKNOWN_EXTERNAL`, `NOT_APPLICABLE`.
