# Documentation language and contribution guide

[English](LOCALIZATION.md) | [Português (Brasil)](LOCALIZATION.pt-BR.md)

## Language policy

- English is the repository's international source language. Brazilian Portuguese (`pt-BR`) is the local operational language.
- Operator-facing guides should have equivalent English and Brazilian Portuguese versions. Put the translation next to its source using the `.pt-BR.md` suffix and add a language selector near the top of both files.
- Keep both versions aligned in scope, warnings, limitations, technical identifiers, commands, examples, links, and evidence. Translate prose and headings; do not translate API names, enum values, schema keys, file paths, command syntax, status labels, hashes, citations, or quoted historical records.
- Update the English and Portuguese versions in the same change. Review both rendered documents and verify relative links and anchors in both.
- Prefer concise, standard Brazilian Portuguese. Keep upstream project names, product names, and established technical terms in their original spelling; explain a term on first use when that helps operators.
- Do not translate Git history, logs, machine-generated evidence, immutable scientific records, third-party source or licenses. These are source records, not user-interface documentation. Add a Portuguese explanation that links to the original when operators need context.
- Keep localization in documentation. Do not change code, schemas, forms, contracts, runtime behavior, dependencies or controls as part of a documentation translation.

## Priorities

1. Installation and getting started (`README.md`).
2. Runtime/provider configuration, deployment, execution, budgets, security and troubleshooting.
3. Maintenance, release/recovery, contribution guidance and roadmap.
4. Architecture and technical references used directly during operations.

GitHub issue-form and pull-request templates are configuration/interface files rather than prose documentation. When explicitly in scope, their user-visible text can be bilingualized while preserving keys, field IDs, machine labels, schema, validation, required flags, links and behavior. Keep translations side by side in the same visible prompt and update them together.

The inventory and rationale for the current templates are recorded in the paired [issue/PR template notes](ISSUE-PR-TEMPLATES.md).

## Exceptions and provenance

Keep evidence-heavy scientific and audit documents, raw manifests, logs, JSON records, hashes, external-source quotations and historical status snapshots in their original language. Translation can change the evidentiary record or make a quotation cease to be exact. This is a deliberate scope exception, not a claim that those materials are unimportant. Where an operator-facing summary is needed, create a separate bilingual guide and link the unmodified source.

`docs/ROADMAP.md` is a large, evidence-rich planning record that includes historical snapshots and scientific gates. The operator-facing sequence is summarized in the equivalent bilingual guides `docs/ROADMAP-OPERATOR.md` and `docs/ROADMAP-OPERATOR.pt-BR.md`. The detailed planning/evidence record remains English-only until it can be translated with line-by-line technical and evidentiary review. Do not treat the summary as a translation of every historical planning entry.

## Review checklist

- [ ] The paired documents describe the same current scope and warnings.
- [ ] Commands, code blocks, identifiers, links, statuses and evidence references were preserved.
- [ ] Both language selectors point to the correct files.
- [ ] Relative links and in-page anchors resolve in both documents.
- [ ] The change is documentation-only and does not alter a form/configuration file.
