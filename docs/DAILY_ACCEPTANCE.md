# Daily acceptance — 30 November 2026

> Current result: [1 December combined-app acceptance](MAC_JARVIS_ACCEPTANCE_2026_12_01.md) supersedes earlier pending native/GUI status. Historical measurements below remain scoped to their original builds.

This is an ARM64 integration candidate tested with disposable profiles and authored study documents. The installed owner app, its profile, the approved Automation Preview, main and JARVIS were preserved. Exact release commit, CI run and archives are identified by the integration artifact; no stable-main release is implied.

## Execution capabilities

Local filesystem, application execution, installed Ollama and GitHub CI were available. The separate Daily window was inspected and authenticated automatically. Desktop input worked initially, then the computer-use connection stalled with an expired continuation. That limits the visual claims below. Product Accessibility and keyboard-event grants were unavailable; screen capture was reported available. No permission prompt was accepted or database modified.

## Acceptance matrix

| Workflow | Result | Evidence and limit |
|---|---|---|
| Bundled auto-start, installed-model discovery and owner authentication | PASS | Actual Daily process; two separate starts using only packaged runtime plus installed Python/Ollama. Backend readiness 0.528 s and 0.318 s; these are backend timings, not first-window timings. |
| Existing process preservation | PASS | Separate profile/port; original Ollama and owner Daily preserved. |
| Signature after use and abrupt launcher exit | PASS | Strict deep verification before/after runtime use; zero runtime cache directories. Previously normal launch invalidated the seal. |
| Full Daily restart and crash cleanup | PASS | Test conversation persisted; watched child stopped only owned GUI/backend after parent exit, without leaving its listener. |
| Repeated double-click and reopen activation | NOT TESTED | Exact-bundle reopen activation implemented; mouse/visual retest blocked by connector loss. Earlier owner nonresponsive warning is not fully resolved by a visual reproduction. |
| Missing dependencies / startup failure explanations | PASS / NOT TESTED | Doctor/launcher regression tests pass; native error-dialog visual acceptance remains open. |
| Stream, follow-up context, stop and regeneration | PASS | Real Qwen 9B study conversation; numeric follow-up, completed SSE, cancellation after a real chunk with retained partial text, regeneration. API evidence, not a complete GUI pass. |
| Installed model switching | PASS / FAIL | Qwen 9B ↔ Llama 3B passed. Gemma 1B answered a simple direct prompt but returned no text in the longer study fixture; keep it unaccepted for study. |
| Rename, pin, archive/restore and restart persistence | PASS | Packaged HTTP/API and real process restart checks. Fresh GUI conversation switching/search is not accepted by this session. |
| Markdown, table, code and math display | PASS / NOT TESTED | Frontend rendering regressions pass; complete real-window rendering remains open. |
| PDF, PPTX, DOCX, TXT and Markdown extraction | PASS | Actual confined native PDFKit / bounded Office/text extraction of synthetic files. No personal study file was opened. |
| Slide/page references and retrieval | PASS | Slide 15 retrieved from a 16-slide fixture; real model cited sampling.pptx, Slide 15 and used the correct values. Not an evaluation of arbitrary long university material. |
| Study summaries, quiz, feedback and follow-up | PASS | A short sourced rule summary, a single question, correct 30 Hz→60 Hz feedback and contextual 25 Hz→50 Hz→100 Hz example. General educational accuracy is not guaranteed. |
| Common Office equations | PASS | Fractions, powers, subscripts and roots preserve structure. Other equations explicitly require visual review. Complex layout/images remain limited. |
| Scanned/unsupported PDF | PASS | Textless synthetic PDF refused honestly; no permission or OCR workaround. |
| Separate chat attachment isolation and removal | PASS | Scoped retrieval; removing an attachment retained the original document. |
| Coding project creation / nested Git refusal | PASS | Actual native-grant API and filesystem checks; canonical Mac path fixture repaired. |
| Real local-model coding, tests and delivery | PASS | Existing-project calculator: three Qwen inference calls, 37.27 seconds, independent command/output checks and delivery. General blank-project/framework workflows remain open. |
| Coding repair, cancellation/resume and status | PASS / NOT TESTED | Scripted integration and regression coverage; latest full-task GUI report still needs visual acceptance. |
| Reviewed Calculator action | PARTIAL | Exact system path and one-use confirmation observed; Calculator process appeared. Its resulting window was not verified because the connector stalled. One-use/invalid-target refusal has native regression coverage. |
| Native automation and Safari helper | NOT TESTED | Owner-granted Accessibility/key events absent. No new Safari window or existing tab was touched by this session. Prior unsafeTarget is not declared resolved on real Safari. |
| Snapshot and isolated restore | PASS | Hash/integrity checks; conversations and five attachments restored into a new database; no original overwritten. |
| Encrypted recovery | PASS | Ten synthetic checks, including files/Git, messages, memory, source preservation and revocation of old approvals. Tiny local fixture only; production-scale recovery remains open. |
| Paid-service independence | PASS for tested path | Local Ollama only, owner-authenticated loopback API; no ChatGPT subscription, Freebuff session, Codex token, cloud key or JARVIS required by these runs. Network settings were not changed. |

## Repairs and regressions

- Signed runtime immutability: disable bytecode before imports and in Python child arguments; verify the package after backend exercise in CI.
- Office Math extraction: four failing regressions now retain common structures or an explicit unsupported-equation marker.
- Provider switching: drop the old provider's model override only for an explicit different provider. Same-provider unapproved overrides remain refused.
- Daily parent death: verify the invoking parent identity and close only owned services when it disappears. Two real crash/restart cycles passed.
- Mac nested-Git test: use the canonical path returned by Finder; production guard remains strict.

Local full regression: **534 discovered, 529 passed, five skipped**. Frontend **103**, Rust **17 passed / one ignored**. Study packaged/live suite **27 checks**, real Daily lifecycle **12 checks**, encrypted recovery **10 checks**. [Machine-readable receipt](acceptance/2026-11-30-daily.json)

## Reproduce safely

Use new output paths and a separately staged Daily app. Never point these checks at the owner's profile:

```sh
python3 -B scripts/daily_study_acceptance.py --daily "/absolute/Separate Daily.app" --output /absolute/new-study-fixture --live
python3 scripts/daily_lifecycle_acceptance.py --daily "/absolute/Separate Daily.app" --output /absolute/new-lifecycle-fixture
```

The lifecycle check launches its own UI/process session and deliberately terminates only that test launcher. It does not prove mouse double-click behavior. CI runs the study harness without --live and checks runtime immutability after use; installed-model results above are separate Mac evidence.

## Installation, backup and rollback

Download a successful integration artifact, verify all archive checksums and extract a fresh Daily copy into a separate folder. Keep the current app/profile and approved preview intact. Follow [Daily use](DAILY_USE.md). These are ad-hoc builds; keep macOS protections enabled.

Before moving to a new candidate with the normal profile, create a verified database snapshot through Settings. That snapshot includes saved conversation/attachment excerpts; original documents and external project files need their own backup. Full encrypted recovery is optional separate tooling. Quit normally, retain the old bundle/profile, and test the new candidate. Restore into a new location and compare before switching; never overwrite a live database. See [recovery](RECOVERY.md).

Readiness: the tested local study/coding path is usable as an integration candidate. Complete GUI/native automation/Safari acceptance, broad framework support, full equation/layout fidelity, production storage/recovery and notarized distribution remain open. Do not treat this report as universal app control or final production certification.
