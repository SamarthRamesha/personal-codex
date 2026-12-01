# Installed Daily acceptance — 30 November 2026

> Current result: [1 December combined-app acceptance](MAC_JARVIS_ACCEPTANCE_2026_12_01.md) supersedes earlier pending native/GUI status. Historical measurements below remain scoped to their original builds.

The everyday installation uses the verified ARM64 `eff0b00eda033701671672f9384a194ed6ba0bd0` build, version 0.2.0, in `~/Applications/Personal Codex Daily.app`. [CI checkpoint](https://github.com/SamarthRamesha/personal-codex/actions/runs/46345685698) passed. A separately signed diagnostic candidate is under investigation; it is not a replacement release.

## Requirements and observed results

PASS means the stated bounded test passed, not universal compatibility. BLOCKED means a required capability or owner action is unavailable. FAIL records an observed failure. NOT TESTED must not be inferred from another test's result.

| Requirement / acceptance condition | Result | Verification versus owner-facing validation |
|---|---|---|
| Launch without a source checkout or Terminal; authenticate automatically | PASS | Installed copy launched through LaunchServices; actual window showed authenticated offline mode and replied using local Qwen. Literal Finder double-click remains NOT TESTED. Installed Python and Ollama are still prerequisites. |
| Keep prior saved records intact | PASS | Consistent database snapshots verified before installation; original conversation/message rows compared equal before adding the clearly named synthetic QA chat. Private inventory and backups are retained locally, never published. |
| Preserve signing after runtime use | PASS | Deep/strict verification after installed startup and two isolated lifecycle runs. Ad-hoc signature, not notarized distribution. |
| Render a real Qwen response and preserve follow-up context | PASS | Actual desktop response showed 42, a Markdown table, Python code block and rendered equation; follow-up returned 84. Displayed response times 3.8 s and 1.7 s are two samples, not benchmarks. |
| Rename, pin, archive and restore a conversation | PASS | Actual desktop controls exercised only on the synthetic QA conversation; original owner conversation left alone. Search and GUI regeneration remain NOT TESTED in this follow-up. |
| Study attached PDF/PPTX/DOCX/TXT/MD, cite a later slide and answer numerical follow-ups | PASS | Installed packaged backend, confined native extraction and local Qwen: 27 checks. Upload-picker and arbitrary university-document fidelity remain NOT TESTED here. |
| Recover across restart and stop only owned processes | PASS | Two disposable installed-app starts, authentication, saved conversation, parent-death cleanup and signature: 12 checks; backend readiness 0.426 s / 0.313 s. These are not complete first-window timings. |
| Repair and deliver a real coding task | PASS | Qwen repaired deliberately incorrect addition; independent unit tests and CLI output passed, verified files delivered. Four inference calls / 41.34 s on this sample. Broader framework delivery and complete task-panel GUI acceptance remain open. |
| Type, press, checkbox, scroll, one-use approval, stale-window refusal, isolation and cancellation | PASS | Installed app's actual native disposable-window check: all 10 checks passed after owner Accessibility approval. |
| Selected-window OCR and protected-window capture refusal | PASS | Owner granted screen recording; installed panel's actual native check passed all 12 checks, including these two. No personal window was selected for OCR. |
| Open a new Safari window and verify the exact page origin before interaction | FAIL | example.com became visible, but the adapter reported verificationFailed; later attempts reported unsafeTarget, including an attempt without concurrent UI inspection. No safe interaction/origin acceptance claimed. |
| Safari same-origin action, changed-origin refusal, cancellation and preservation of existing tabs | NOT TESTED | Must be tested through the repaired real adapter. Existing in-memory policy tests are verification only. |
| Restore synthetic data into a new destination | PASS | Installed study snapshots restored conversation and five attachments; encrypted recovery drill passed 10 checks. Production-scale recovery and backup retention automation remain open. |
| Work without paid AI services or JARVIS | PASS for tested workflows | Local Ollama inference; authenticated loopback backend. No cloud API, subscription or server connection used. Internet downloads are still needed when explicitly installing new dependencies. |
| Remove obsolete installations safely | PASS for four identified copies | Four inactive old Daily/test bundles moved into recoverable quarantine, with content hashes verified. Installed app, separate rollback copy, source checkouts, approved preview and every data profile retained. Other development outputs remain intentionally preserved. |

## Safari defect: risk-controlled repair

**Input/preconditions:** owner-approved Accessibility and keyboard posting; supported Safari; a disposable new window; reviewed HTTPS destination. **Expected output:** one newly identified window bound to the exact HTTPS origin. **Failure:** website can load while the adapter rejects its verification; unsafeTarget also reproduces.

The instrumented real attempt failed at `identify_new_window`: **existing windows 0 / new windows 5**. An incomplete initial accessibility window list was being treated as the pre-creation baseline. A subsequent population/restoration of Safari's existing windows made them indistinguishable from the one requested with Cmd-N. The repair waits for a settled, successful window-list read before creating a window; an empty list gets a bounded initialization grace period, and read errors cannot masquerade as zero windows. The original ambiguity and origin guards stay enforced. Ten permanent readiness/state-transition tests bring the helper total to **52 passing checks**. This repairs the observed baseline race at component level; live cold/running Safari and the earlier origin-verification failure still need retesting before acceptance.

Candidate failure diagnostics report only a fixed stage, window counts and navigation booleans, never window titles, addresses, page contents or credentials. The diagnostic candidate has a separate app identity and disposable profile/port. Launch it through normal macOS LaunchServices: directly launching its executable attributes privacy checks differently. Its rebuilt ad-hoc signature no longer matches the prior approval, so the owner must renew only the diagnostic app's Accessibility grant. The installed Daily and approved preview have not been overwritten.

Exit criteria: reproduce and identify the failed guard; add a permanent regression; pass actual cold/running Safari tests, harmless reviewed action, changed-origin refusal, stale/cancelled approval and existing-window preservation. Re-run relevant native regressions, sign a separate candidate, verify the published commit and CI before considering installation. Never relax identity/origin checks just to produce a passing result.

## Quality model and measurement limits

This review uses the product-quality model in [ISO/IEC 25010:2023, edition 2](https://www.iso.org/standard/78176.html), rather than claiming certification. The standard defines nine product-quality characteristics. The observations below assess risks; no entire characteristic is declared satisfied from one fixture.

| Quality area | Evidence and remaining risk |
|---|---|
| Functional suitability | Bounded chat/study/coding results pass; Safari and general framework work remain incomplete. |
| Performance efficiency | Measured two backend starts, two short UI answers and one coding run. Cold-model variance, peak memory and sustained workloads need measurement. |
| Compatibility | Tested ARM64 Mac and installed Ollama; Safari compatibility currently fails. |
| Interaction capability | Actual everyday chat and native fixture usable; upload picker, search and broad task GUI still need validation. |
| Reliability | Two crash/restart samples and recovery regressions pass; these do not establish a long-term crash rate. |
| Security | Authentication, one-use approval, selected-window isolation and protected capture refusal tested; Safari origin gates remain strict. |
| Maintainability | Separate frontend/backend/native modules, reproducible harnesses, bounded diagnostic errors and explicit evidence limits. |
| Flexibility | Installed local runtime works without checkout; external Python/Ollama prerequisites and ad-hoc distribution limit portability. |
| Safety | Test-owned scopes and recoverable backups reduce observed risks; no blanket safety assurance or permission bypass. |

Final local verification of unchanged eff0 source: backend **534 discovered / 529 passed / five skipped** with HTTP tests enabled; frontend **103 passed** and TypeScript passed; Rust **17 passed / one ignored**; installed native helper **42 in-memory checks**. Native fixture and actual UI results above are separate validation evidence. Counts do not replace user outcomes.

Repair checkpoint `cdb7de9` passed [all hosted CI jobs](https://github.com/SamarthRamesha/personal-codex/actions/runs/46397643439), and its full ARM64 desktop build passed locally. A further local packaging failure was reproduced: Swift's default module cache was outside the allowed project folders. Packaging now uses a fresh temporary compiler cache and removes only that owned cache on exit. The same restricted packaging command then succeeded; the newly signed package passed 16 extraction/isolation/restore checks. No compiler, SDK or system permission was changed. The repaired Safari build still needs actual browser acceptance.

Private receipts contain installation/rollback locations, per-profile backup hashes and synthetic test outputs. Keep them outside Git. Before rollback, quit normally and preserve any new conversations; restore databases into an isolated destination first. The old bundle remains available, but it predates the signed-runtime repair and is not a clean current release.
