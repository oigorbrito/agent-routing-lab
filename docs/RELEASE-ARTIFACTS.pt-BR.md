# Artefatos da versão, recuperação e backup

[English](RELEASE-ARTIFACTS.md) | [Português (Brasil)](RELEASE-ARTIFACTS.pt-BR.md)

## O que a versão contém

| Arquivo | Finalidade |
|---|---|
| `agent_routing_lab-0.0.1-py3-none-any.whl` | Pacote instalável (harness, cascade, deployment, adapters, memory, observability, simulation, benchmark) |
| `agent_routing_lab-0.0.1.tar.gz` | Distribuição do código-fonte |
| `SHA256SUMS`, `MANIFEST.json` | Hashes dos dois arquivos acima, commit de origem e lista do que não está incluído |

O wheel é reproduzível bit a bit: duas compilações do mesmo commit com o mesmo `SOURCE_DATE_EPOCH` produziram o mesmo hash. A distribuição do código-fonte tem conteúdo de membros idêntico entre compilações; somente os metadados gzip diferem. Publique os arquivos de uma única compilação e mantenha o manifest junto deles.

Compile a partir de um checkout limpo da tag:

```bash
python -m pip install build
SOURCE_DATE_EPOCH=1764806400 python -m build --sdist --wheel --outdir dist .
python scripts/release_manifest.py --dist dist --commit <TAG_COMMIT_SHA> --version 0.0.1
```

`SOURCE_DATE_EPOCH` é um timestamp fixo (`1764806400`, 2025-12-04 00:00 UTC) usado para tornar as builds reprodutíveis. Não é a data da release. Use o mesmo valor em cada recompilação que deva gerar os mesmos arquivos.

## O que a versão não contém e por quê

| Item | Motivo | Como obter |
|---|---|---|
| Pacote treinado da Fase 2 (`routerbench-phase2.zip`, 494,928,813 bytes) | O dataset RouterBench, do qual os artefatos derivam, declara **nenhuma licença**. A redistribuição não está autorizada | Procedimento de recuperação abaixo |
| Código-fonte upstream FrugalGPT e LLM Routing Engine | Referenciados, não copiados. Clonados pelo operador nos commits fixados | Commits fixados no README e em `THIRD-PARTY-NOTICES.md` |
| Snapshot de embeddings MiniLM e tokenizer DistilBERT | Apache-2.0, mas provisionados em uma revisão fixada com checagem de hashes; não são necessários no pacote | `scripts/provision_phase2_embedding.py` e `scripts/provision_phase2_frugalgpt.py` |
| Credenciais de provedores | Nunca armazenadas | Cofre de segredos do operador, somente na sessão |
| Dados retidos (teste) | Nunca usados ou distribuídos | Não aplicável |

## Identificadores dos artefatos retidos

| Artefato | SHA-256 | Observação |
|---|---|---|
| ZIP do pacote Fase 2 | `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2` | 494,928,813 bytes |
| `provenance.json` | `220eb2bf1b8546e76be556185a8ff4223d3751c1554c691936e1b638a2377bbb` | Atestação de build `75977158`; Rekor `4233982433` |
| Log de treinamento, execução 47152552477 | `2035271019997818c17b692019300e1b57d5e0f02ccbaaee593bc0a22d62e572` | Commitado em `docs/evidence/phase2-training/` |
| Log do gate do corpus, execução 46901600809 | `1187ddefca06ddac9e0421c74942f6bbdcd6b905c24da932f252f191ed23da33` | Commitado em `docs/evidence/phase2-training/` |
| Pacote de backup (abaixo) | `aa361ed8255693440ed3d54dba50ef681f2a66f973e8d402cd9c4b65a885b59f` | 495,364,622 bytes |

## Recuperação

1. **Do GitHub (enquanto retido):** `scripts/fetch_phase2_package.py` encontra a cópia preservada não expirada mais recente, `routerbench-phase2-trained-artifacts-preserved`, e só a aceita se o ZIP interno corresponder ao SHA-256 acima. A cópia preservada expira em 2027-03-04, a menos que uma execução de verificação de PR a atualize.
2. **Do pacote de backup:** extraia o pacote e execute `sha256sum -c SHA256SUMS` dentro da pasta extraída. Cada entrada deve exibir `OK`.
3. **Valide o pacote:** `python scripts/validate_phase2_artifacts.py --artifacts-dir <extracted package>` deve imprimir `"status": "valid"`.
4. **Valide a atestação:** `gh attestation verify provenance.json --repo oigorbrito/agent-routing-lab`.

## Pacote de backup

`arl-backup-2026-12-04.zip` (495,364,622 bytes, SHA-256 `aa361ed8255693440ed3d54dba50ef681f2a66f973e8d402cd9c4b65a885b59f`) contém:

- `phase2/package/` — ZIP do pacote e `provenance.json`;
- `phase2/logs/` — log de treinamento e log do gate do corpus;
- `phase2/MANIFEST.json`, `phase2/RESTORE.md`;
- `bloco2-run01/` — evidências da execução 01, com rótulos da chave do provedor redigidos. Os hashes originais estão em `docs/evidence/bloco2/run-01/MANIFEST.json`;
- `SHA256SUMS` — hashes de cada item acima.

Este pacote é um backup privado do proprietário. Não é um artefato de release e não deve ser publicado, pois contém o pacote treinado.

**Status:** criado e verificado no ambiente do operador deste repositório. Ainda **não está armazenado fora desta máquina**. Copiá-lo para armazenamento independente é uma ação do operador (consulte a solicitação consolidada).
