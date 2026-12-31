# Idiomas da documentação e guia de contribuição

[English](LOCALIZATION.md) | [Português (Brasil)](LOCALIZATION.pt-BR.md)

## Política de idiomas

- Inglês é o idioma internacional de origem do repositório. Português brasileiro (`pt-BR`) é o idioma operacional local.
- Guias voltados ao operador devem ter versões equivalentes em inglês e português brasileiro. Coloque a tradução ao lado do original, com o sufixo `.pt-BR.md`, e adicione um seletor de idioma próximo ao topo de ambos os arquivos.
- Mantenha as versões alinhadas em escopo, avisos, limitações, identificadores técnicos, comandos, exemplos, links e evidências. Traduza prosa e títulos; não traduza nomes de API, valores de enumeração, chaves de schema, caminhos, sintaxe de comandos, rótulos de status, hashes, citações ou registros históricos citados.
- Atualize as versões em inglês e português na mesma alteração. Revise os dois documentos renderizados e verifique links relativos e âncoras em ambos.
- Prefira português brasileiro conciso e padrão. Mantenha nomes de projetos upstream, produtos e termos técnicos estabelecidos na grafia original; explique um termo na primeira ocorrência quando isso ajudar o operador.
- Não traduza histórico Git, logs, evidências geradas por máquina, registros científicos imutáveis, código de terceiros ou licenças. São registros de origem, não documentação de interface. Quando o operador precisar de contexto, acrescente uma explicação em português que aponte para a fonte original.
- Mantenha a localização no escopo documental. Não altere código, schemas, formulários, contratos, comportamento em execução, dependências ou controles durante a tradução da documentação.

## Prioridades

1. Instalação e primeiros passos (`README.md`).
2. Configuração do runtime e do provedor, implantação, execução, orçamento, segurança e solução de problemas.
3. Manutenção, versão/recuperação, contribuição e roadmap.
4. Arquitetura e referências técnicas usadas diretamente nas operações.

Templates de issues e pull requests do GitHub são arquivos de interface/configuração, não prosa documental. Quando estiverem explicitamente no escopo, seus textos visíveis podem ser bilíngues desde que sejam preservados chaves, IDs de campos, rótulos usados por máquina, schema, validação, obrigatoriedade, links e comportamento. Mantenha as traduções lado a lado no mesmo texto visível e atualize-as juntas.

O inventário e a justificativa dos templates atuais estão registrados nas [notas sobre templates de issue/PR](ISSUE-PR-TEMPLATES.pt-BR.md).

## Exceções e proveniência

Mantenha no idioma original documentos científicos e de auditoria com muitas evidências, manifests brutos, logs, registros JSON, hashes, citações de fontes externas e snapshots históricos de status. Traduzir esses itens pode alterar o registro probatório ou deixar uma citação imprecisa. Essa é uma exceção deliberada de escopo, não uma indicação de que esses materiais sejam irrelevantes. Se for necessário um resumo operacional, crie um guia bilíngue separado e ligue-o à fonte sem modificá-la.

`docs/ROADMAP.md` é um registro de planejamento extenso e rico em evidências, com snapshots históricos e gates científicos. A sequência voltada ao operador está resumida nos guias bilíngues equivalentes `docs/ROADMAP-OPERATOR.md` e `docs/ROADMAP-OPERATOR.pt-BR.md`. O registro detalhado de planejamento/evidências permanece somente em inglês até que possa ser traduzido com revisão técnica e probatória linha a linha. Não trate o resumo como tradução de todos os registros históricos do planejamento.

## Lista de revisão

- [ ] Os documentos pareados descrevem o mesmo escopo e os mesmos avisos atuais.
- [ ] Comandos, blocos de código, identificadores, links, status e referências de evidência foram preservados.
- [ ] Os seletores de idioma apontam para os arquivos corretos.
- [ ] Links relativos e âncoras internas funcionam nos dois documentos.
- [ ] A alteração contém somente documentação e não altera arquivo de formulário/configuração.
