# Dependency security remediation — December 11, 2026

The required OSV-backed pip-audit run fails on `demo` (90a3cfb) on three
advisories for orjson 3.11.9: PYSEC-2026-4403, PYSEC-2026-4405 and
PYSEC-2026-4406. No orjson release fixes them (OSV last affected: 3.13.0).
orjson 3.12.0 and 3.13.0 add a fourth advisory, PYSEC-2026-4404.

The backend never imports orjson. Two transitive packages did: `langgraph-sdk`
(the remote LangGraph Server client, which we do not use) and `langsmith`
(the tracing client, which `main.py` force-disables for PHI). Upstream replaced
orjson with `meteorjson`, the patched fork that Trail of Bits maintains.

## Change

Only the `[tool.uv] constraint-dependencies` block changes; `langgraph` stays
at 1.2.14.

| Package | Previous | Selected | Note |
|---|---|---|---|
| langgraph-sdk | 0.4.6 | 0.4.16 | constraint raised |
| langsmith | 0.9.7 | 0.16.12 | new floor `>=0.16.11` |
| meteorjson | — | 3.13.0 | new, replaces orjson |
| httpx2 | — | 2.18.1 | new, required by langsmith since 0.12.0 |
| httpcore2 | — | 2.18.1 | new, required by httpx2 |
| truststore | — | 0.10.5 | new, required by httpx2 / httpcore2 |
| httpx2-jsfetch | — | 1.0 | locked only; marker `sys_platform == "emscripten"`, not installed on CPython |
| orjson | 3.11.9 | removed | |

## Evidence (checked 2026-12-11)

- OSV: no advisories for any selected version above.
- Provenance (PyPI trusted publishing attestations): langsmith 0.16.12 from
  `langchain-ai/langsmith-python`; meteorjson 3.13.0 from `trailofbits/meteorjson`;
  httpx2 and httpcore2 2.18.1 from `pydantic/httpx2` (Pydantic's maintained fork
  of httpx, used also by the OpenAI Python SDK 3.0); truststore 0.10.5 from
  `sethmlarson/truststore`. langgraph-sdk 0.4.16 has no attestation, the same as
  earlier LangChain releases.
- Typosquatting: low risk; httpx2 and httpcore2 are the Pydantic projects linked
  from langsmith's own pull request that adopted them.
- Malware and supply-chain news searches found no incident for these packages
  or their maintainers.
- These checks do not guarantee the absence of undisclosed vulnerabilities.

## Accepted risks

- Release age: langsmith, langgraph-sdk, meteorjson, httpx2 and httpcore2 are
  1-4 days old. The project owner acknowledged the full package list and waived
  the usual 7-day wait on 2026-12-11, to unblock CI on `demo`.
- meteorjson is a temporary fork; Trail of Bits supports it until 2027-05-31.
  Re-check before then.
- langsmith moves from 0.9.7 to 0.16.12. Tracing stays force-disabled; the
  regression run is the backend test suite and pip-audit.
