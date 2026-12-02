# Personal Codex

[![Verify Personal Codex](https://github.com/SamarthRamesha/personal-codex/actions/workflows/verify.yml/badge.svg)](https://github.com/SamarthRamesha/personal-codex/actions/workflows/verify.yml)

A private AI assistant for your Mac. Chat with an installed Ollama model, study local files, and review changes to coding projects. Your conversations stay available after you quit.

**Mac + JARVIS:** real CPU inference works on the owner's server through verified SSH, alongside the Mac's local Ollama. The integration adds automatic private reconnection, streamed answers, saved computer attribution and guarded Mac fallback, including app startup during a real model outage. The server runtime is still temporary across reboots. A reviewed, owner-approved [ZimaOS app deployment](docs/JARVIS_ZIMAOS_PROPOSAL.md) passed eleven confined CI checks; actual installation is blocked because the supported import conversion did not expose the complete critical settings for verification. The system-service alternative still requires administrator authentication. See [current acceptance](docs/MAC_JARVIS_ACCEPTANCE_2026_12_01.md) and [connection behavior](docs/JARVIS_CONNECTION.md).

**Recommended installed Mac release — 2 December 2026:** **Personal Codex.app**, version0.2.0/build4, source **8e6bbbb**. The updated app includes the SSH authentication/identity and timeout repairs. Two complete 14-check native/OCR runs, actual Mac/JARVIS GUI chat, slide-cited study, reviewed memory, saved history/restart, real-model coding and recovery passed. The archive matches all49 installed app entries and signing remains valid. [Download the tested ARM64 release](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-2026-12-02-8e6bbbb) · [Exact source CI](https://github.com/SamarthRamesha/personal-codex/actions/runs/46828443222) · [Everyday use, evidence and rollback](docs/OWNER_HANDOFF.md). The previous working app is preserved. **Permanent JARVIS remains blocked by unavailable legitimate administrator authentication; its current model is temporary. Safari automation remains unsupported/fail-closed.** Stable main is unchanged.

## Start here

- [Owner handoff — exact app, verification and remaining blockers](docs/OWNER_HANDOFF.md).

- [Install and use Personal Codex Daily](docs/DAILY_USE.md) — double-click the ARM64 candidate, start a chat, or attach a study file.
- [Getting started](docs/GETTING_STARTED.md) — run the prepared Mac app or build from source.
- [What works and what remains](docs/IMPLEMENTATION_MATRIX.md) — current evidence and limits.
- [Mac automation](docs/MAC_AUTOMATION.md) — reviewed controls; native fixture/OCR accepted, broader app and Safari compatibility still limited.
- [Mac actions](docs/MAC_ACTIONS.md) — applications, documents and Finder, with one-use review.
- [Home-server integration](DEPLOYMENT.md) — architecture, required controls and deployment gates.
- [Documentation index](docs/README.md) — developer, security and operations guides.

## What you can do

| Capability | Available now |
|---|---|
| Local conversations | Persisted history, model selection, streaming, stop and retry |
| Coding tasks | Plan, edit an isolated Git worktree, test, repair and review results |
| Full-task delivery | Deliver verified files to an approved project; preserve conflicting changes |
| Project references | Import selected local excerpts, explicitly add them to search, inspect attribution and remove them |
| Mac actions | Review and open an installed app or selected document; reveal a selected file/folder in Finder |
| Dependencies | Review exact locked npm packages, confirm downloads, install with lifecycle scripts disabled |
| Development preview | Review a declared plain-Node entry; start/stop one owned loopback listener |
| Local inference | Existing Ollama models; no silent cloud fallback or automatic model downloads |
| Private JARVIS inference | Real SSH-connected light model, automatic discovery, attribution and guarded Mac fallback; permanent server startup blocked by unverified import conversion/admin authentication |

Mac actions open destinations. The separate **Mac automation** panel implements selected-window inspection, reviewed native input and local screen reading. Its 14 real disposable-window checks passed in the combined Daily app. This bounded acceptance does not establish compatibility with every application or unrestricted autonomous workflows; Safari remains unaccepted. See the [current evidence and limits](docs/MAC_JARVIS_ACCEPTANCE_2026_12_01.md).

## Run on the prepared Mac

From this checkout:

```sh
python3 scripts/offline_workstation.py
```

Choose **Connect backend** for local coding and chat. The launcher selects the newest available reviewed bundle, preferring the source-built integration candidate, then `data/mac-actions-app/Personal Codex.app`, and uses the existing local model cache. Compiled bundles and private profiles are intentionally excluded from Git.

The launcher manages its own loopback services. If another Ollama or Personal Codex instance already owns its ports, it stops with an explanation; it does not kill or reconfigure your existing service. Add `--reuse-ollama` explicitly to use an already running loopback Ollama without managing it. **Mac actions** can also be used directly in the built native app without connecting a backend.

For another machine, follow the [source-build guide](docs/GETTING_STARTED.md). The repository does not include models or a portable signed installer.

## How it fits together

```mermaid
flowchart LR
  UI[Native Mac app] --> Local[Local authenticated backend]
  Local --> Model[Mac Ollama model]
  UI --> Actions[Reviewed local Mac opening actions]
  UI -. Private HTTPS: deployment pending .-> Server[JARVIS persistent backend]
  Worker[Outbound Mac inference worker] -. Polls approved HTTPS endpoint .-> Server
  Worker --> Model
```

The Python backend owns approvals, persistence and task state. The native bridge owns selected local capabilities. A remote backend cannot use the Mac opening commands. The proposed server profile keeps repository execution disabled and inference worker-only until separate acceptance allows more.

## Verification

Current local backend regression on 2 December: **572 passed, 5 skipped, 577 discovered**. The newer source also passed ten real-model JARVIS/Mac fallback/recovery checks on synthetic conversations. [Exact repaired-source CI](https://github.com/SamarthRamesha/personal-codex/actions/runs/46820101065) tracks backend, frontend and ARM64 packaging separately. Hosted inference is scripted; actual installed-app and server evidence is recorded in the [owner handoff](docs/OWNER_HANDOFF.md). A green source build is not installed automation or permanent-server acceptance.

Real qwen3.5:9b repair and a web calculator from supplied manifest/independent tests passed. Actual desktop settings, opening proposal/cancel, dependency installation, preview readiness and chat controls were exercised. Product cross-app automation still requires owner permission/acceptance; no universal coding or system-automation success is claimed. [Acceptance inventory](docs/PRODUCT_COMPLETION.md)

## Privacy and boundaries

Project access and changes stay within approved scope. Exact approvals, stale-file checks, cancellation and explicit resume preserve user changes. Imported text remains untrusted. Default logs and model metrics avoid adding prompt or credential payloads. No telemetry or silent cloud routing is enabled by the local-first profile.

A personal Mac is a trusted local environment, not a complete hostile multi-user sandbox. Server deployment, whole-volume quotas, production-scale encrypted recovery, notarized distribution and general cross-app automation remain unfinished. Read the [security policy](SECURITY.md) and [threat model](docs/THREAT_MODEL.md).

## Contributing and checking

See [CONTRIBUTING.md](CONTRIBUTING.md). Python backend tests use the standard library; frontend and native builds use their committed lockfiles. Optional integrations remain optional. Never commit runtime profiles, credentials, model files, private server inventory or personal documents.
