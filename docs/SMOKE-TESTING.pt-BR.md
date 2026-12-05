# Teste offline de integração e resiliência

[English](SMOKE-TESTING.md) | [Português (Brasil)](SMOKE-TESTING.pt-BR.md)

**O que é:** uma verificação ponta a ponta do harness contra um **simulador local** de um endpoint HTTP de modelo. O simulador é executado em `127.0.0.1`, usa respostas roteirizadas e é determinístico.

**O que não é:** evidência sobre qualquer provedor real. Um resultado aprovado demonstra que o harness se comporta conforme especificado diante do simulador. Nada demonstra sobre comportamento, latência, preço ou disponibilidade de um serviço real de modelos. Por isso, os relatórios trazem o campo `"evidence": "local simulator; not a real provider"`.

## Execução

```
python scripts/smoke_integration.py                       # all scenarios, text table
python scripts/smoke_integration.py --report runs/smoke-report.json
python scripts/smoke_integration.py --only malformed_json  # one scenario
make smoke                                                # same as the report command
```

O código de saída `0` significa que todos os cenários atenderam às expectativas. O comando não requer rede além de loopback, credencial ou serviço pago. `runs/` é ignorado pelo Git.

A suíte de testes executa os mesmos cenários:

```
python -m unittest discover -s tests
```

## Componentes

| Componente | Função |
|---|---|
| `simulation/provider.py` | Endpoint HTTP roteirizado vinculado a `127.0.0.1` em uma porta efêmera. Registra cada solicitação, inclusive se chegou ao endpoint. A autenticação é verificada antes de consumir uma etapa roteirizada. |
| `adapters/http_model.py` | `HttpModel`: contrato de modelo da cascata sobre JSON/HTTP. Valida configuração, mapeia erros para exceções tipadas e repete somente falhas elegíveis, dentro de um limite fixo de tentativas e prazo total. |
| `simulation/smoke.py` | Tabela de cenários, executor, expectativas e relatório. |
| `scripts/smoke_integration.py` | O comando único. |

## Contrato de solicitação e resposta

Solicitação: `POST <base_url><path>` com `Authorization: Bearer <api_key>` (quando uma chave está configurada) e corpo `{"model": "<id>", "prompt": "<task>"}`.

Sucesso: HTTP 200 com um objeto JSON. `output` é obrigatório e deve ser uma string. `usage.input_tokens` e `usage.output_tokens` são inteiros não negativos opcionais. `cost` é opcional: `null` ou um número finito não negativo. `cost_source` é opcional e, se presente, não pode estar vazio.

## Mapeamento de erros e novas tentativas

| Condição | Erro | Repete? |
|---|---|---|
| HTTP 401, 403 | `ProviderAuthError` | não |
| HTTP 429 | `ProviderRateLimited` (respeita `Retry-After`, com limite máximo) | sim |
| HTTP 5xx, falha de conexão ou conexão interrompida | `ProviderUnavailable` | sim |
| Timeout de socket | `ProviderTimeout` | sim, dentro do prazo total |
| Outros 4xx | `ProviderRejected` | não |
| Corpo que viola o contrato | `MalformedResponse` | não |
| Limite de tentativas ou prazo total atingido | `RetryBudgetExceeded` | final |

O backoff é exponencial a partir de `backoff_base_s` e limitado por `backoff_cap_s`. Uma tentativa que terminaria após o prazo total não é iniciada. As tentativas nunca excedem `max_attempts` (1 a 10).

**Custo após novas tentativas:** uma resposta obtida depois de uma ou mais tentativas falhas informa custo desconhecido (`cost: null`). Tentativas anteriores também podem ter sido cobradas, portanto o custo da resposta bem-sucedida não é o custo total.

**Nenhuma solicitação após abandono:** quando a proteção do engine abandona uma chamada (timeout ou cancelamento), o adaptador para antes da tentativa seguinte e durante a espera entre tentativas. Os testes verificam isso no nível de rede.

## Validação da configuração

Recusada na construção, antes de qualquer solicitação:

- URL com credenciais embutidas, query ou fragment;
- esquema diferente de `http` ou `https`, ou host ausente;
- chave de API contendo espaços em branco, caracteres de controle ou caracteres não ASCII;
- chave obrigatória ausente;
- timeouts não positivos ou não finitos, timeout total menor que o timeout de tentativa, limite de backoff menor que sua base;
- limite de tentativas fora de 1–10 ou custo estimado negativo ou não finito.

A chave nunca aparece em `repr` nem em mensagens de erro.

## Cenários

| Cenário | O que exercita | Resultado esperado |
|---|---|---|
| `happy_path_escalation` | Resposta fraca recusada, resposta forte aceita | success, custo conhecido |
| `auth_rejected` | HTTP 401, sem nova tentativa | failed, `ProviderAuthError`, uma solicitação |
| `rate_limited_then_ok` | HTTP 429 uma vez, depois sucesso | success, custo desconhecido |
| `server_error_exhausted` | HTTP 500 em todas as tentativas | failed, `RetryBudgetExceeded`, três solicitações |
| `unavailable_connection_dropped` | Conexão fechada sem resposta | failed, três solicitações |
| `provider_unreachable` | Nenhum listener no endereço | failed, `RetryBudgetExceeded` |
| `malformed_json` | HTTP 200 com corpo não JSON | failed, `MalformedResponse` |
| `malformed_cost` | Custo fornecido como string | failed, `MalformedResponse` |
| `engine_call_timeout` | Provedor não responde; timeout por chamada | timeout |
| `partial_failure_during_escalation` | Modelo fraco tem sucesso, forte falha | failed, custo total desconhecido |

## Formato do relatório

```json
{
  "all_passed": true,
  "scenarios": [
    {
      "scenario": "malformed_json",
      "description": "HTTP 200 with a body that is not JSON",
      "status": "failed",
      "expected_status": "failed",
      "reason": "model sim-weak failed: MalformedResponse: response body is not valid UTF-8 JSON",
      "duration_ms": 0.0,
      "total_cost": null,
      "provider_requests": {"sim-weak": 1, "sim-strong": 0},
      "checks": {"status": true, "reason": true, "provider_requests": true, "total_cost_known": true},
      "passed": true,
      "evidence": "local simulator; not a real provider"
    }
  ]
}
```

Durações são tempos de parede na máquina que executou o teste e variam entre execuções. Status, motivos e contagens de solicitações são determinísticos.

## Testes

| Arquivo | Abrangência |
|---|---|
| `tests/test_http_model.py` | Validação da configuração, contrato de solicitação e resposta, respostas malformadas, 401/403/429/5xx, limites de tentativas, backoff, prazos, cancelamento durante backoff e janela de abandono |
| `tests/test_integration_resilience.py` | Concorrência (12 execuções), recuperação após interrupção do provedor, threads de worker vazadas, ausência de tráfego após cancelamento, comando de smoke e relatório |

Foram executadas verificações por mutação no adaptador: remover a verificação de abandono, remover o limite de tentativas e manter o custo após tentativas falhas fazem pelo menos um teste falhar.

## Limitações conhecidas

- O simulador cobre o contrato HTTP definido pelo repositório. Não modela a API de qualquer provedor real.
- Testes de tempo usam relógios reais com margens generosas e verificam resultados que não dependem de tempos exatos.
- No Windows, uma conexão a uma porta localhost fechada pode expirar em vez de ser recusada. O cenário verifica o resultado, não o mecanismo, e usa timeout curto por tentativa.
- Não é possível medir aqui tentativas falhas que um provedor real cobre; o adaptador informa o custo como desconhecido.
- O timeout por chamada do engine é fornecido pela alteração runtime-closure; este trabalho depende dela.
