# Personal Codex0.2.1 — professional QA,3December2026

Application source: `83f063113bd2bdc970760c2ed0904eedcd38ec72`. ARM64, build5. Integration branch only; stable main was not changed.

## Release decision

Installed chat, packaged runtime, source matching and exact-source CI passed. **Final installed native/OCR acceptance remains pending replacement of the outer launcher's stale macOS permission entry. Do not describe this build as completely accepted yet.** The previous0.2.0/build4 app is preserved for rollback. No final-app rebuild is planned during permission acceptance.

## Evidence by environment

| Environment | Result and practical scope |
|---|---|
| Actual Mac, isolated backend regression |586 tests discovered,581 passed,5 explicitly skipped;155.546s. Optional-dependency/real-environment skips are not passes. |
| Actual Mac, frontend |22 files,108 tests passed; production TypeScript/Vite build passed. |
| Actual Mac, native Rust |18 passed,1 explicit live-model test ignored. The patched nested-blob regression runs in a bounded child. |
| Actual Mac, Swift policy helper |79 synthetic policy checks passed. These do not replace permission-dependent UI checks. |
| Actual Mac, packaged Python selection |3 checks passed: choose supported runtime, reject unsupported-only inventory, bound an unresponsive probe. |
| Actual Mac, packaged lifecycle |12 checks passed; isolated backend readiness0.644s/2.299s; saved conversation survived restart, parent death closed its backend, signatures remained valid and existing Ollama remained live. |
| Actual Mac, packaged real-model study |27 checks passed in138.1s: PDF/PPTX/DOCX/TXT/Markdown, numeric citation, contextual follow-up, quiz feedback, installed-model switch, regeneration, cancellation retaining partial output, chat isolation, snapshot and separate restore. Synthetic documents only. |
| Actual Mac, real-model coding |6 checks passed in27.96s: repair/delivery on a disposable repository with independent delivered-code tests. Not arbitrary-project certification. |
| Actual JARVIS plus real Mac |10 checks passed: real server answer, actual Mac fallback during a client-only simulated outage, real server reconnection. Server service was not stopped. |
| Actual JARVIS, packaged backend startup |12 checks passed: consented automatic discovery, real answer, persisted answer after backend restart, explicit disconnect, owned listener/process cleanup. No server reboot. |
| Actual installed GUI |Real Mac Qwen3.5 9B answered70Hz for35Hz;81.8s. Real JARVIS0.5B answered56 for7×8;0.7s. Streaming and computer labels observed. Mac answer survived normal quit/reopen; conversation switching restored the correct provider. Isolated profile only. These unequal workloads/model sizes are not a comparative benchmark. |
| Actual installed native/OCR |PENDING replacement of the stale outer-launcher permission entry. Read-only permission events identify a saved code-requirement mismatch for local.personalcodex.daily; enabling the nested window app does not resolve it. Earlier release's14-check passes do not count for these changed signed bytes. |
| Hosted CI |[Exact83f0631 run](https://github.com/SamarthRamesha/personal-codex/actions/runs/47025025993): backend, frontend, native packaging all passed. Recovery dependency installed from pinned requirements. |
| Distribution integrity |Deep strict ad-hoc signatures passed;49 regular app entries matched source-bound candidate, extracted archive and installation. Python runtime modules/scripts match committed source. No private config, database, model weights or credential files bundled. |

## Defects reproduced and repaired

- P1 public SSH setup: a private owner-specific key was assumed for every new user. Existing installations retain compatibility; new installations can use ordinary SSH identities/agent or select an existing private identity. Identity metadata is validated without reading key contents. Credentials stay out of status/messages.
- P1 IPv6 SSH endpoints: canonicalization lost address brackets and could not survive revalidation. Round-trip regression now passes.
- P1 public startup: an older Python executable could be chosen ahead of an installed supported runtime. Selection now checks compatibility with a bounded, isolated probe.
- P2 private configuration: a FIFO could block a read, hardlinks were accepted and growth after the metadata check was not bounded. Nonblocking/no-follow regular-file checks and a2049-byte maximum read now fail closed. FIFO, hardlink, oversized-growth and compatibility regressions passed.
- P2 readiness: a read-only doctor operation created an absent profile. It now reports the planned location without writing it.
- Dependency hardening: patched KaTeX inherited-option handling, Rust URL nested-blob stack overflow and cookie encryption nonce behavior after fork. Existing explicit math trust restrictions remain. No app exploit of the cookie condition is claimed.
- Safari is disabled at both UI and generic native scope boundaries. Its unsupported workflow was not made to appear successful by relaxing guards.

## Security review and limits

npm audit reports0 known findings after pinned KaTeX0.18.2 and the transitive override. Rust lock updates are url2.5.9, form_urlencoded1.2.3 and cookie0.18.3. OSV found residual chrono/proc-macro-error maintenance notices and an older glib unsoundness advisory in the whole cross-platform lockfile; all three are absent from this ARM64 Mac dependency tree. This is not a blanket security guarantee or certification of other targets.

Known-pattern scan:1413 reachable published text blobs,0 potential high-confidence matches; protected files, binaries and oversized blobs were excluded. History was not rewritten. Current app/source archives were checked separately for protected paths and accidental private runtime files. No actual owner conversation, personal document, password or key content was inspected. The dedicated existing server credential was used only for authorized private inference and never printed or uploaded.

Local models can produce incorrect answers/code/citations. Automation remains selected-window, permission-dependent and reviewed; it is not universal autonomous system control. Other browser compatibility is experimental. Encrypted recovery has a64MiB envelope cap; hard whole-volume quotas, full-machine/off-device recovery, trusted automatic updates and Developer-ID notarization remain unavailable.

## Repository and recoverable cleanup

README now includes an authentic new-app screenshot, verified prerequisites, local-only setup, features, usage, architecture, limitations and troubleshooting. Four superseded root status/handoff/log/task records were preserved under docs/history with warnings and corrected links. Regression tests, security tooling, recovery tooling, source history and untracked user work were retained. Ignore rules now protect profiles, models, logs, tokens and private connection settings. Upstream dependency notices are included; the owner requested no new project license.

Four explicitly approved old app bundles were moved from the home Applications folder into recoverable quarantine: Daily(Mac+JARVIS), Daily, JARVIS and Safari Acceptance.67,096,708bytes were preserved with before/after content verification. **Permanently deleted:0. Disk space recovered:0.** Separately, the previous accepted0.2.0/build4 app was preserved before installing0.2.1. Current profiles, project files, models, credentials, permissions and unrelated applications were not removed or reset. Local exact paths/hashes are in QUARANTINE_RECEIPT.json and INSTALL_RECEIPT.json beside this session's private evidence.

## JARVIS permanent-service status

The existing inference service works now, but remains temporary/RAM-backed and is not reboot-persistent. Permanent installation is blocked by unavailable legitimate server administrator authentication. No privilege bypass, Docker/family-container change, firewall/Tailscale change, OS upgrade or server reboot was performed. The already reviewed dedicated-service proposal requires an authorized administrator privately authenticating; do not send that password in chat.

## Bounded inference measurements

In the three-turn synthetic fallback sequence, server answers took0.693s and1.117s, with first text at0.462s and0.903s. Mac fallback took4.080s, with first text at3.569s. Provider-reported generation rates were35.1/38.8tokens per second for the small server model and7.7 for Mac9B. These are different model sizes/prompts and short answers, not a controlled performance comparison or sustained-load benchmark. The separately observed installed Mac GUI answer took81.8s, so no consistently low-latency claim is made. Family-server stress testing and whole-server restart were not performed.
