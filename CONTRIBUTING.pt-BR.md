# Contribuição

[English](CONTRIBUTING.md) | [Português (Brasil)](CONTRIBUTING.pt-BR.md)

## Processo de contribuição

1. Abra ou referencie uma issue quando a alteração não for trivial.
2. Trabalhe em uma branch, em vez de fazer commit diretamente na branch principal.
3. Mantenha as alterações delimitadas e fáceis de revisar.
4. Adicione ou atualize testes quando o comportamento mudar.
5. Execute a verificação canônica local (além da suíte de testes da sua stack):

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

6. Abra um pull request que descreva a alteração e as evidências executadas.
7. Não informe um check como aprovado a menos que tenha sido executado contra a alteração atual.

## Contribuições aceitas

As alterações devem preservar as interfaces e invariantes documentadas, evitar incluir binários gerados no controle de versão e manter as mudanças de dependências explícitas e fáceis de revisar.

## Política de testes

Na inicialização do repositório, os testes podem ser mínimos. Com a evolução do projeto, o nível-alvo OSPS aplicável determina se testes automatizados de CI, execução de testes documentada e uma política de atualização de testes se tornam obrigatórios. Consulte `docs/MATURITY.md`.
