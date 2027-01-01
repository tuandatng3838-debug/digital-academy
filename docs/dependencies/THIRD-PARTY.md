# Dependency inventory and review

Linux x86_64 CPython 3.12 lock pins exact wheel hashes. Node lock pins web dependencies. Clean offline install and `pip check` passed. On 2027-01-01 npm audit reported 0 known findings; pip-audit reported 0 known findings across 30 installed packages (including packaging tools). These are point-in-time results, not a security certification. Upstream licenses govern redistribution; verify license files/notices before redistributing third-party binaries. Qwen3-1.7B-GGUF Apache-2.0; llama.cpp MIT, version/checksums in scripts.

## Python installed packages
| Package | Version | Declared license metadata |
|---|---|---|
| SQLAlchemy | 2.0.44 | MIT |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.9.0 | MIT |
| anyio | 4.17.0 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| defusedxml | 0.7.1 | PSFL |
| et_xmlfile | 2.0.0 | MIT |
| fastapi | 0.141.1 | MIT |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| openpyxl | 3.1.5 | MIT |
| pip | 26.3 | MIT |
| psycopg | 3.2.13 | LGPL-3.0-only |
| psycopg-binary | 3.2.13 | LGPL-3.0-only |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| python-multipart | 0.0.32 | Apache-2.0 |
| starlette | 1.11.2 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.52.1 | BSD-3-Clause |
| websockets | 16.0 | BSD-3-Clause |

## Web lock packages
| Package | Version | Declared license metadata |
|---|---|---|
| @babel/code-frame | 7.29.20 | MIT |
| @babel/compat-data | 7.29.17 | MIT |
| @babel/core | 7.29.21 | MIT |
| @babel/generator | 7.29.21 | MIT |
| @babel/helper-compilation-targets | 7.29.17 | MIT |
| @babel/helper-globals | 7.29.17 | MIT |
| @babel/helper-module-imports | 7.29.17 | MIT |
| @babel/helper-module-transforms | 7.29.20 | MIT |
| @babel/helper-plugin-utils | 7.29.17 | MIT |
| @babel/helper-string-parser | 7.29.20 | MIT |
| @babel/helper-validator-identifier | 7.29.20 | MIT |
| @babel/helper-validator-option | 7.29.17 | MIT |
| @babel/helpers | 7.29.20 | MIT |
| @babel/parser | 7.29.21 | MIT |
| @babel/plugin-transform-react-jsx-self | 7.29.7 | MIT |
| @babel/plugin-transform-react-jsx-source | 7.29.7 | MIT |
| @babel/template | 7.29.17 | MIT |
| @babel/traverse | 7.29.20 | MIT |
| @babel/types | 7.29.20 | MIT |
| @esbuild/aix-ppc64 | 0.25.12 | MIT |
| @esbuild/android-arm | 0.25.12 | MIT |
| @esbuild/android-arm64 | 0.25.12 | MIT |
| @esbuild/android-x64 | 0.25.12 | MIT |
| @esbuild/darwin-arm64 | 0.25.12 | MIT |
| @esbuild/darwin-x64 | 0.25.12 | MIT |
| @esbuild/freebsd-arm64 | 0.25.12 | MIT |
| @esbuild/freebsd-x64 | 0.25.12 | MIT |
| @esbuild/linux-arm | 0.25.12 | MIT |
| @esbuild/linux-arm64 | 0.25.12 | MIT |
| @esbuild/linux-ia32 | 0.25.12 | MIT |
| @esbuild/linux-loong64 | 0.25.12 | MIT |
| @esbuild/linux-mips64el | 0.25.12 | MIT |
| @esbuild/linux-ppc64 | 0.25.12 | MIT |
| @esbuild/linux-riscv64 | 0.25.12 | MIT |
| @esbuild/linux-s390x | 0.25.12 | MIT |
| @esbuild/linux-x64 | 0.25.12 | MIT |
| @esbuild/netbsd-arm64 | 0.25.12 | MIT |
| @esbuild/netbsd-x64 | 0.25.12 | MIT |
| @esbuild/openbsd-arm64 | 0.25.12 | MIT |
| @esbuild/openbsd-x64 | 0.25.12 | MIT |
| @esbuild/openharmony-arm64 | 0.25.12 | MIT |
| @esbuild/sunos-x64 | 0.25.12 | MIT |
| @esbuild/win32-arm64 | 0.25.12 | MIT |
| @esbuild/win32-ia32 | 0.25.12 | MIT |
| @esbuild/win32-x64 | 0.25.12 | MIT |
| @jridgewell/gen-mapping | 0.3.13 | MIT |
| @jridgewell/remapping | 2.3.5 | MIT |
| @jridgewell/resolve-uri | 3.1.3 | MIT |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT |
| @jridgewell/trace-mapping | 0.3.31 | MIT |
| @rolldown/pluginutils | 1.0.0-beta.11 | MIT |
| @rollup/rollup-android-arm-eabi | 4.71.1 | MIT |
| @rollup/rollup-android-arm64 | 4.71.1 | MIT |
| @rollup/rollup-android-x64 | 4.71.1 | MIT |
| @rollup/rollup-darwin-arm64 | 4.71.1 | MIT |
| @rollup/rollup-darwin-x64 | 4.71.1 | MIT |
| @rollup/rollup-freebsd-arm64 | 4.71.1 | MIT |
| @rollup/rollup-freebsd-x64 | 4.71.1 | MIT |
| @rollup/rollup-linux-arm-gnueabihf | 4.71.1 | MIT |
| @rollup/rollup-linux-arm-musleabihf | 4.71.1 | MIT |
| @rollup/rollup-linux-arm64-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-arm64-musl | 4.71.1 | MIT |
| @rollup/rollup-linux-loong64-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-loong64-musl | 4.71.1 | MIT |
| @rollup/rollup-linux-ppc64-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-ppc64-musl | 4.71.1 | MIT |
| @rollup/rollup-linux-riscv64-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-riscv64-musl | 4.71.1 | MIT |
| @rollup/rollup-linux-s390x-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-x64-gnu | 4.71.1 | MIT |
| @rollup/rollup-linux-x64-musl | 4.71.1 | MIT |
| @rollup/rollup-openbsd-x64 | 4.71.1 | MIT |
| @rollup/rollup-openharmony-arm64 | 4.71.1 | MIT |
| @rollup/rollup-win32-arm64-msvc | 4.71.1 | MIT |
| @rollup/rollup-win32-ia32-msvc | 4.71.1 | MIT |
| @rollup/rollup-win32-x64-gnu | 4.71.1 | MIT |
| @rollup/rollup-win32-x64-msvc | 4.71.1 | MIT |
| @types/babel__core | 7.20.5 | MIT |
| @types/babel__generator | 7.27.1 | MIT |
| @types/babel__template | 7.4.4 | MIT |
| @types/babel__traverse | 7.28.0 | MIT |
| @types/estree | 1.0.11 | MIT |
| @types/react | 19.1.6 | MIT |
| @types/react-dom | 19.1.6 | MIT |
| @vitejs/plugin-react | 4.5.2 | MIT |
| baseline-browser-mapping | 2.11.46 | Apache-2.0 |
| browserslist | 4.30.0 | MIT |
| caniuse-lite | 1.0.30001835 | CC-BY-4.0 |
| convert-source-map | 2.0.0 | MIT |
| csstype | 3.2.4 | MIT |
| debug | 4.4.3 | MIT |
| electron-to-chromium | 1.5.518 | ISC |
| esbuild | 0.25.12 | MIT |
| escalade | 3.2.0 | MIT |
| fdir | 6.5.0 | MIT |
| fsevents | 2.3.3 | MIT |
| gensync | 1.0.0-beta.2 | MIT |
| js-tokens | 4.0.0 | MIT |
| jsesc | 3.1.0 | MIT |
| json5 | 2.2.3 | MIT |
| lru-cache | 5.1.1 | ISC |
| ms | 2.1.3 | MIT |
| nanoid | 3.3.20 | MIT |
| node-releases | 2.0.72 | MIT |
| picocolors | 1.1.1 | ISC |
| picomatch | 4.0.7 | MIT |
| postcss | 8.5.35 | MIT |
| react | 19.1.0 | MIT |
| react-dom | 19.1.0 | MIT |
| react-refresh | 0.17.0 | MIT |
| rollup | 4.71.1 | MIT |
| scheduler | 0.26.0 | MIT |
| semver | 6.3.2 | ISC |
| source-map-js | 1.3.0 | BSD-3-Clause |
| tinyglobby | 0.2.17 | MIT |
| typescript | 5.8.3 | Apache-2.0 |
| update-browserslist-db | 1.4.1 | MIT |
| vite | 6.4.6 | MIT |
| yallist | 3.1.1 | ISC |

## Optional live Web Push dependencies

The optional Linux x86_64 CPython 3.12 lock pins 20 resolved wheels (including shared base packages). Offline hash-required installation and pip check passed. The combined installed dependency set was audited on 2027-01-01: 44 packages, 0 known findings. Optional dependencies are not required for the disabled demo. Upstream package metadata lists pywebpush, py-vapid (MPL-2.0), cryptography (Apache-2.0 OR BSD-3-Clause), http-ece (MIT), requests (Apache-2.0), aiohttp (Apache-2.0 AND MIT) and their transitive dependencies; see the optional lock for exact versions.
