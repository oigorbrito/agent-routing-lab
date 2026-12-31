# Third-party notices

This package does **not** redistribute third-party source code, model weights, or datasets. The components below are referenced or installed at runtime. Each is shown with the license verified at the time of release.

## Upstream integrations (referenced at pinned commits, cloned by the operator)

| Component | Use | Pinned revision | License | Source of license |
|---|---|---|---|---|
| FrugalGPT (`stanford-futuredata/FrugalGPT`) | Native cascade adapter | `2b23e6acbd4b39f71912816640dcc59e45aa4b5e` | Apache-2.0 | GitHub license API |
| LLM Routing Engine (`mangnit/llm-routing-engine`) | Native router and verifier adapter | `0e1bf796e1d9599d33776d5ae5d9f91931df5c88` | MIT (Copyright (c) 2026 Manoj S S) | upstream `LICENSE` file at the pinned revision |

## Models and data (provisioned by the operator, not included)

| Component | Use | License | Note |
|---|---|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` (revision `119db08db89d1ebea18d6ca349f22ef21052e0d5`) | Embeddings for the LRE path | Apache-2.0 | Hugging Face card metadata |
| `distilbert-base-uncased` | Tokenizer of the FrugalGPT scorers | Apache-2.0 | Hugging Face model card |
| RouterBench code (`withmartian/routerbench`) | Corpus preparation scripts | MIT | GitHub license API |
| RouterBench dataset (`withmartian/routerbench`) | Source of the trained artifacts | **Not declared** on the dataset card | Trained artifacts derived from it are **not** redistributed |
| Models served by external providers (for example `mistralai/mistral-small-2603`, `openai/gpt-5.6-sol`) | Live calls, not used by default | Provider terms apply | Not part of the package |

## Python dependencies (optional extras, installed by the operator)

Verified from the installed metadata of the reference runtime environment:

| Package | Version tested | License |
|---|---|---|
| numpy | 1.26.4 | BSD-3-Clause |
| pandas | 2.3.3 | BSD-3-Clause |
| scikit-learn | 1.9.1 | BSD-3-Clause |
| scipy | 1.17.1 | BSD-3-Clause |
| torch (CPU build) | 2.15.0+cpu | BSD-3-Clause and other permissive licenses bundled by PyTorch; see its metadata |
| transformers | 4.45.2 | Apache-2.0 |
| sentence-transformers | 3.3.1 | Apache-2.0 |
| huggingface-hub | 0.36.2 | Apache-2.0 |
| tokenizers | 0.20.3 | Apache-2.0 |
| safetensors | 0.8.0 | Apache-2.0 |

No dependency is copied into this package. If a dependency is later vendored, its license notice must be added here before release.
