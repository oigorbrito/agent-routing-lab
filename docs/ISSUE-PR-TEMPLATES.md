# Issue and pull request templates

[English](ISSUE-PR-TEMPLATES.md) | [Português (Brasil)](ISSUE-PR-TEMPLATES.pt-BR.md)

The repository includes a bug report form, a feature/change request form, and a pull request template under `.github/`. They request observable evidence, reproduction steps, acceptance criteria, verification results, maturity/release impact, and confirmation that credentials were not committed.

The issue forms (`.github/ISSUE_TEMPLATE/*.yml`) and pull request template are consumed by GitHub as interface/configuration files. They are intentionally left unchanged in this documentation-only localization pass so their keys, schema, validation, and behavior remain intact. Their current labels and prompts are primarily English; operators may provide report content in Brazilian Portuguese. Translating the form UI requires a separate authorized configuration change and review of GitHub's supported form behavior.

Do not change template field IDs, YAML keys, validation rules, required flags, labels, or contact URLs as part of a prose translation. Keep the evidence rule `IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED` and the result vocabulary `PASS`, `GAP`, `UNKNOWN_EXTERNAL`, `NOT_APPLICABLE` unchanged.
