# Issue and pull request templates

[English](ISSUE-PR-TEMPLATES.md) | [Português (Brasil)](ISSUE-PR-TEMPLATES.pt-BR.md)

The repository includes a bug report form, a feature/change request form, and a pull request template under `.github/`. They request observable evidence, reproduction steps, acceptance criteria, verification results, maturity/release impact, and confirmation that credentials were not committed.

The issue forms (`.github/ISSUE_TEMPLATE/*.yml`) and pull request template are consumed by GitHub as interface/configuration files. Their visible labels and instructions are bilingual; the keys, field IDs, schema, validation, and behavior remain unchanged. Operators may provide report content in either language.

For future changes, update visible English and Brazilian Portuguese text together. Do not change template field IDs, YAML keys, validation rules, required flags, machine labels, or contact URLs as part of translation. Keep the evidence rule `IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED` and the result vocabulary `PASS`, `GAP`, `UNKNOWN_EXTERNAL`, `NOT_APPLICABLE` unchanged.
