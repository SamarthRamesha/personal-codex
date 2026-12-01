# Mac + JARVIS acceptance — 1 December 2026

Use **Personal Codex Daily (Mac + JARVIS).app**. The accepted ARM64 application is source **14bedbc716d05d999702193a0ec26ea4954b833f**, version 0.2.0, bundle build 3. The older Daily and Automation Preview remain preserved. The separately named Safari Acceptance app is a diagnostic candidate, not the everyday app.

[Download the accepted app and matching source](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-daily-2026-11-30-14bedbc) · [Accepted app CI](https://github.com/SamarthRamesha/personal-codex/actions/runs/46453853971) · [Machine-readable acceptance](acceptance/2026-12-01-mac-jarvis.json)

This report supersedes earlier pending native-permission status. It does not certify unrestricted Mac control or permanent server installation.

## What passed on the actual installed Mac

All tests used disposable windows, synthetic conversations and separate test profiles. No owner conversation was used as a test input.

| Check | Result and scope |
|---|---|
| Native automation and screen reading | **PASS: all 14 real checks.** Text entry, button presses, checkboxes, scrolling, read-only preparation, one-use approvals, exact window binding, stale-window refusal, secure-field omission, selected-window isolation, screenshot/OCR, protected-window capture refusal and cancellation. The owner renewed permissions for this exact installed app; all three permission probes are available. |
| Real Mac chat | **PASS.** The saved Nyquist example reopened with 50 Hz; a new context-dependent follow-up returned **100 Hz**, attributed to Mac / Qwen3.5 9B, in 9.8 seconds. |
| Real JARVIS chat in the final GUI | **PASS.** A server answer of 72 reopened; a new follow-up returned **144**, attributed to JARVIS / Qwen2.5 0.5B, in 0.9 seconds. The earlier final-app answer of 72 took 1.8 seconds. |
| Normal quit and restart | **PASS.** Both new answers, their computer/model attribution and selected provider reopened after a normal quit/relaunch. JARVIS became ready automatically without another Connect action. |
| Study | **PASS: 27 live checks** against the exact installed runtime. PDF, PPTX, DOCX, TXT and Markdown extraction; grounded answers, quiz/feedback, stop/regenerate, attachment isolation, snapshots and isolated restore. Total run 79.79 seconds. |
| Coding | **PASS.** The exact installed runtime used real Mac inference to repair a disposable calculator, independently ran its tests and completed reviewed delivery. Six acceptance checks, 14.48 seconds. |
| Signature and release match | **PASS.** Deep strict signature verified after use. All 48 archived application file/symlink entries matched the installed app, with no mismatches. |

The study and coding runs exercised the installed backend through their acceptance harnesses. They are not additional claims that every study/coding GUI control was manually operated. Normal LaunchServices launch and GUI restart passed; a literal Finder double-click was not separately observed this session.

## Real server recovery already accepted

The preserved 14-check live scenario stopped only the approved temporary inference process, started the application while that model was unavailable, generated a real Mac fallback answer, restarted the owned model and obtained another real server answer after automatic discovery. The exact extracted final archive also passed 12 real JARVIS startup/restart/persistence checks. These are application/process restart tests, **not a server reboot test**.

JARVIS was rechecked read-only on 1 December: the model listener remains on `127.0.0.1:8792`; its current storage is RAM-backed. The app uses authenticated, strictly verified SSH forwarding without public ports or a Mac listening tunnel. Mac inference remains independent.

## Safari remains unaccepted

The accepted app created a fresh example.com window and verified its origin with 43 controls. Subsequent read-only refresh/preparation refused `targetChanged`, reproduced twice before any interaction executed. A separately observed disposable Safari window was still present. One identified test window was closed; existing tabs were not operated.

Integration source **cd9e30739c59e6e4798df57c4470a4f1f8295973** adds a narrowly validated, uniquely matching Safari window UUID under the same process identity and Boolean-only failure diagnostics. It never chooses a window by title or list position. All 75 in-memory helper checks and [all hosted CI jobs](https://github.com/SamarthRamesha/personal-codex/actions/runs/46563799193) passed.

That source is in the separate **Personal Codex Safari Acceptance.app**, preserving the accepted app's signed bytes and permissions. Its actual permission check still reported unavailable. Its own owner-approved Accessibility/screen-recording grant and live refresh, harmless action, changed-origin refusal and cancelled-browser-scope tests remain pending. A successful navigation or a policy test is not a full Safari workflow pass.

## Permanent JARVIS storage: exact remaining administrative dependency

The owner approved a dedicated protected `/DATA/PersonalCodex` installation and `personal-codex-inference.service`. The hash-pinned installer reuses the verified runtime/model, runs inference as the existing nonroot user, binds loopback only, limits CPU/memory/tasks and hides family storage. No permanent installation has happened: noninteractive sudo required authentication, and no administrator password is available. No credentials were guessed or reset.

Approved installer SHA256: `966566f6fb09d96cbb80edc292fa1a3275beebd4019819014c59a7404eb7999f`.

Approved unit SHA256: `8f6ec42c16bc38732ff6ad3b84d8d06f56e9f569ab688ae49f118a49453dd0cc`.

The existing signed-in ZimaOS dashboard was inspected read-only. Its supported web terminal showed a separate login prompt; no credentials or commands were entered. ZimaOS also provides [custom application import](https://www.zimaspace.com/docs/zimaos/app-store/paperless-ai-install). The current UI warned that only the first container in a multi-container Compose definition would be imported. Docker-managed storage is durable ext4, but this alone does not establish permission, loopback binding, resource limits or a protected model filesystem for a new app. No manifest was submitted and no container was installed.

The dashboard route is a possible separately scoped deployment, not an authentication bypass or an accepted replacement for the approved service. A pinned image, single-container configuration, conversion/security validation, rollback and explicit approval would be required before applying it. The presumed versioned official image tag was not found; no substitute image was downloaded or deployed.

The bounded existing action is for an already authorized administrator to authenticate the owner's **Complete approved JARVIS installation.command** privately in Terminal. Its offline syntax, argument parsing and installer/unit hash checks passed. Then verify only the dedicated service's stop/start, health, enablement, real inference, reconnection and Mac fallback. A whole-server reboot requires separate authorization. Do not promise boot persistence until installation and the stated checks pass.

## Checksums, daily use and rollback

| Published archive | SHA256 |
|---|---|
| Personal-Codex-Daily-Mac-JARVIS-ARM64-14bedbc.zip | `9d98374cc784eef5dafc7f172b708f68ba8dd27f5c5d2f2f6695b98b8e997b16` |
| Personal-Codex-source-14bedbc.zip | `94204bb75ea578bc6faaed357e2d69e1258a46ef20f59ba152cf1c585548bcf0` |

Open the combined Daily app normally. Choose **Mac · study & conversation** for the stronger local model, **Mac · coding** for projects, or **JARVIS · light chat** for the smaller server model. Previously consented private settings reconnect automatically; Tailscale and the existing usable SSH identity are required. Attach a study file and ask about a specific page/slide. Reopen saved conversations from the sidebar. [Daily instructions](DAILY_USE.md) · [Connection behavior](JARVIS_CONNECTION.md)

Keep the prior app, all profiles and verified backups. Quit the candidate before reopening the preserved older Daily. Restore snapshots into a separate location, never over newer live data. No owner profile, backup, installed model, approved Preview, family service or stable-main history was replaced by this acceptance session.

The accepted app remains ad-hoc signed, not notarized. Broad application compatibility, unrestricted automation, complete Office layout/equation fidelity, production-scale encrypted recovery, hard storage quotas and permanent server boot recovery remain outside this acceptance. No paid cloud model was needed for the tested paths.
