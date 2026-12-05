# Templates de issues e pull requests

[English](ISSUE-PR-TEMPLATES.md) | [Português (Brasil)](ISSUE-PR-TEMPLATES.pt-BR.md)

O repositório inclui um formulário de relato de bug, um formulário de solicitação de funcionalidade/alteração e um template de pull request em `.github/`. Eles pedem evidências observáveis, etapas de reprodução, critérios de aceitação, resultados de verificação, impacto em maturidade/release e confirmação de que nenhuma credencial foi commitada.

Os formulários de issue (`.github/ISSUE_TEMPLATE/*.yml`) e o template de pull request são consumidos pelo GitHub como arquivos de interface/configuração. Eles foram intencionalmente mantidos inalterados nesta etapa de localização exclusivamente documental para preservar chaves, schema, validação e comportamento. Seus rótulos e instruções atuais são principalmente em inglês; operadores podem preencher o conteúdo do relato em português brasileiro. Traduzir a interface dos formulários requer uma alteração de configuração autorizada separadamente e revisão do comportamento suportado pelo GitHub.

Não altere IDs dos campos, chaves YAML, regras de validação, campos obrigatórios, rótulos ou URLs de contato como parte de uma tradução textual. Mantenha inalteradas a regra de evidência `IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED` e a lista de resultados `PASS`, `GAP`, `UNKNOWN_EXTERNAL`, `NOT_APPLICABLE`.
