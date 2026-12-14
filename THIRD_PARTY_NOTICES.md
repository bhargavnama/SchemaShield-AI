# Third-party notices

The [MIT license](LICENSE) applies to original SchemaShield material owned by BhargavNama, including project source, tests, documentation, original synthetic fixtures, and project-generated evidence. Third-party components retain their upstream licenses, copyright notices, and attribution terms.

The source checkout references the components below. Users, local builds, and CI obtain dependencies, image layers, runtime and browser binaries, and model weights separately. The source checkout contains no vendored copy of these packages or binaries. The upstream packages carry their own license and notice files.

## Python dependencies and build backend

| Declared terms | Component and locked version |
| --- | --- |
| MIT | annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, attrs 26.1.0, FastAPI 0.165.0, h11 0.16.0, iniconfig 2.3.1, jsonschema 4.26.0, jsonschema-specifications 2025.9.1, pluggy 1.7.0, Pydantic 2.14.4, pydantic-core 2.50.5, pydantic-settings 2.16.3, pytest 9.2.0, PyYAML 6.0.4, referencing 0.37.0, rfc3339-validator 0.1.4, rpds-py 2026.9.1, Ruff 0.17.6, six 1.17.0, typing-inspection 0.4.5 |
| BSD-2-Clause | lazy-object-proxy 1.13.0, Pygments 2.21.0 |
| BSD-3-Clause | Click 8.5.1, Colorama 0.4.6, httpcore 1.0.9, HTTPX 0.29.0, idna 3.20, openapi-schema-validator 0.9.0, python-dotenv 1.2.4, Starlette 1.10.0, Uvicorn 0.55.0 |
| Apache-2.0 | jsonschema-path 0.5.0, openapi-spec-validator 0.9.0, opentelemetry-api 1.45.3, pathable 0.6.0, Playwright 1.66.0 |
| Apache-2.0 OR BSD-2-Clause | packaging 26.4 |
| MIT AND PSF-2.0 | greenlet 3.5.6 |
| PSF-2.0 | typing-extensions 4.16.0 |
| MPL-2.0 | certifi 2026.11.20 |
| MIT · separate build dependency | setuptools 80.9.0 |

These declarations come from the H5.1 inventory of installed wheel metadata and license files, with the H5.4.1 Playwright refresh and upstream evidence for Colorama and the build backend. Keep the license files supplied with redistributed dependencies. In particular, preserve the applicable NOTICE for openapi-spec-validator and review the MPL-2.0 terms for any redistribution of certifi. [Detailed evidence](docs/release/H5_RELEASE_READINESS.md#r-03--draft-licensing-and-notice-inventory) · [Colorama 0.4.6](https://github.com/tartley/colorama/blob/0.4.6/LICENSE.txt) · [Setuptools 80.9.0](https://raw.githubusercontent.com/pypa/setuptools/v80.9.0/LICENSE)

## Runtimes, tooling, and models

| Component | License or notice scope |
| --- | --- |
| Validation image inputs | uv 0.13.15 is available under MIT or Apache-2.0. CPython 3.12.16 carries PSF and additional bundled terms. Debian Bookworm packages carry package-specific copyright and licenses. Image redistribution requires reviewing the full layer and package inventory. |
| Docker Desktop | Separately obtained under Docker's subscription terms. |
| Playwright and Chromium | Playwright is Apache-2.0. Its driver includes LICENSE, NOTICE, and ThirdPartyNotices, including credit for code derived from Puppeteer. Chromium carries its own license and bundled third-party notices. |
| Node.js and GitHub Actions | Node.js carries its upstream license and bundled notices. The workflow refers to externally obtained GitHub Actions by commit SHA. |
| Ollama and Qwen3 | Ollama's upstream runtime is MIT. The separately obtained Qwen3 8B Q4_K_M model is listed under Apache-2.0 by Ollama, and Qwen's upstream model card declares Apache-2.0. |

[uv](https://github.com/astral-sh/uv/blob/main/docs/reference/policies/license.md) · [CPython](https://docs.python.org/3.12/license.html) · [Debian](https://www.debian.org/legal/licenses/) · [Docker Desktop](https://www.docker.com/legal/docker-subscription-service-agreement/) · [Playwright](https://github.com/microsoft/playwright-python/blob/main/LICENSE) · [Chromium](https://chromium.googlesource.com/chromium/src/+/main/LICENSE) · [Node.js](https://github.com/nodejs/node/blob/main/LICENSE) · [Ollama](https://github.com/ollama/ollama/blob/main/LICENSE) · [Ollama model listing](https://ollama.com/library/qwen3:8b) · [Qwen upstream model card](https://huggingface.co/Qwen/Qwen3-8B)
