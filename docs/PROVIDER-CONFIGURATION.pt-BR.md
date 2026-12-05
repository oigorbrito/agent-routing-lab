# Configuração de provedores: documentados, mas não ativados

[English](PROVIDER-CONFIGURATION.md) | [Português (Brasil)](PROVIDER-CONFIGURATION.pt-BR.md)

**Status:** o repositório contém um adaptador HTTP (`adapters/http_model.py`) e um simulador local. **Nenhum provedor real está configurado, foi chamado ou testado.** Nada neste repositório faz uma solicitação paga e nenhuma credencial real é armazenada aqui. Este documento descreve como um chamador configuraria um endpoint real. Ativá-lo é uma decisão de implantação, fora deste repositório.

## O que existe

- `HttpModelConfig` valida o endpoint e os timeouts antes de qualquer solicitação.
- `HttpModel` implementa o contrato de modelo da cascata usando a solicitação e a resposta JSON descritas em `docs/SMOKE-TESTING.md`.
- O adaptador recusa URLs com credenciais embutidas, query strings ou fragments e esquemas diferentes de `http` e `https`.
- O adaptador ignora proxies de ambiente. As solicitações vão somente para `base_url`.
- A chave de API nunca é incluída em `repr` nem em mensagens de erro.

## O que um endpoint real exigiria e este repositório não fornece

1. **Um provedor que implemente este contrato de solicitação.** O contrato deste repositório é genérico e foi definido para testes. A maioria das APIs públicas de provedores usa outro formato de solicitação e resposta. Um adaptador específico precisaria mapear o formato e ser testado contra o comportamento documentado do provedor.
2. **Dados de custo do provedor.** O adaptador lê um campo `cost`. Um provedor real pode informar uso em tokens e preços, o que exigiria uma tabela de preços; essa tabela não está no repositório.
3. **Credenciais em um cofre de segredos.** O adaptador recebe a chave como string. Cabe à implantação fornecer essa string ao processo. Não coloque chaves no repositório, exemplos, fixtures ou logs. O armazenamento de rastreamentos redige valores que parecem credenciais, mas não é um cofre de segredos.
4. **Um responsável pelo orçamento.** Antes de qualquer chamada real, alguém deve ser responsável pelo limite de gastos e a configuração da execução deve definir `max_cost` e `max_calls`.
5. **Autorização explícita.** Conforme `docs/BENCHMARK-PREPARATION.md` e `AGENTS.md`, uma chamada a provedor real não é feita sem autorização explícita do usuário para aquele provedor e orçamento.

## Como configurar um endpoint real, depois de autorizado

```python
import os
from adapters.http_model import HttpModel, HttpModelConfig

model = HttpModel(HttpModelConfig(
    base_url="https://provider.example.com",          # the real endpoint, set by the deployment
    model_id="model-id-from-the-provider",
    api_key=os.environ["PROVIDER_API_KEY"],          # read from the environment at runtime; never hard-coded
    path="/v1/generate",
    require_auth=True,                               # refuse to start without a key
    attempt_timeout_s=10.0,
    total_timeout_s=30.0,
    max_attempts=3,
    estimated_cost=0.02,                             # a caller estimate, used only for pre-call budget checks
))
```

Antes da primeira chamada real, confira:

- se a solicitação e a resposta documentadas pelo endpoint correspondem ao contrato de `docs/SMOKE-TESTING.md` ou se existe um adaptador para ele;
- se a chave está no ambiente, não em um arquivo que possa ser incluído em um commit;
- se `max_cost`, `max_calls` e os limites de tempo estão definidos na solicitação;
- se o armazenamento de rastreamentos é um arquivo novo e seu conteúdo é tratado como sensível;
- se a primeira chamada usa a menor entrada aceitável e o responsável pelo orçamento foi informado.

## Padrões que mantêm provedores desativados

- `HttpModelConfig` não tem endpoint padrão.
- O comando de smoke, o exemplo ponta a ponta e os testes usam somente simuladores em `127.0.0.1`. O comando de smoke não permite escolher outro host.
- A CI obrigatória não chama provedores nem referencia segredos. O único workflow que lê uma credencial é `jules-api-connectivity`, uma verificação manual (`workflow_dispatch`) de conectividade que não faz chamadas a modelos. Os testes ao vivo em `integration_tests/` precisam dos checkouts upstream nativos e não fazem parte da suíte offline.

## O que não foi comprovado

- Que algum provedor real aceite o formato de solicitação do adaptador.
- Que as tentativas e o mapeamento de erros do adaptador correspondam aos códigos de erro documentados por algum provedor real.
- Que o custo informado por um provedor real corresponda à fatura.
- Latência, disponibilidade e comportamento de limites de taxa de qualquer serviço real.
