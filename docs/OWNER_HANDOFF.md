# Personal Codex owner handoff — 2 December 2026

**Use the existing Personal Codex Daily (Mac + JARVIS) app. The two-computer chat system works, but permanent JARVIS startup is BLOCKED and Safari automation is unsupported. This is not a completed permanent-server release.**

## Which app to open

`/Users/macbramesha/Applications/Personal Codex Daily (Mac + JARVIS).app`

Accepted ARM64 build: **0.2.0, build 3**, source **14bedbc716d05d999702193a0ec26ea4954b833f**. [Accepted app and matching source](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-daily-2026-11-30-14bedbc) · [Its successful CI](https://github.com/SamarthRamesha/personal-codex/actions/runs/46453853971).

The original Daily, Automation Preview, working combined app and their permissions remain preserved. The separate Safari Acceptance app is a diagnostic copy, not the recommended app. The working app is locally signed, not notarized; keep macOS protections enabled.

| Download | SHA256 |
|---|---|
| Accepted ARM64 app archive | `9d98374cc784eef5dafc7f172b708f68ba8dd27f5c5d2f2f6695b98b8e997b16` |
| Matching accepted source archive | `94204bb75ea578bc6faaed357e2d69e1258a46ef20f59ba152cf1c585548bcf0` |

## What is actually verified

| Workflow | Status | Evidence and limits |
|---|---|---|
| Installed Mac chat, saved conversations and normal quit/restart | **PASS** | Actual GUI on 1 December: Mac follow-up 50→100 Hz; JARVIS 72→144; both saved histories and model/computer labels reopened. |
| Private server inference and automatic connection | **PASS** | Actual temporary JARVIS model, verified SSH and dedicated inference authentication. Earlier installed startup/recovery checks passed. |
| Current source: JARVIS → Mac fallback → JARVIS | **PASS** | Ten real-model API checks on 2 December; only the client outage was simulated. Saved attribution remained JARVIS/Mac/JARVIS. No server service was stopped. |
| Installed PDF/PPTX/DOCX/TXT/Markdown study | **PASS** | 27 real-model checks on 1 December, including grounded follow-up, quiz, cancellation, isolation, snapshots and separate restore. Not universal document fidelity. |
| Installed coding workflow | **PASS** | Bounded calculator repair, independent tests and reviewed delivery; six checks on 1 December. Not arbitrary-project certification. |
| Installed native automation/OCR | **PASS**, bounded | One completed 14-check disposable-window run. Repeated-run reliability is not established; the separate candidate later refused stale observations. |
| Safari browser workflows | **FAIL / unsupported** | The separate candidate refused window identity again on 2 December. No reviewed action executed. Scope stopped and diagnostic app quit. Guards were preserved. |
| SSH authentication/timeout reporting in the accepted installed app | **NOT UPDATED** | The integration-source repair is not installed. An SSH sign-in or identity failure can still look like an outage and use already consented Mac fallback; inspect the answer’s computer label. |
| Permanent JARVIS storage and container startup | **BLOCKED** | No container installed. The import conversion could not be fully verified before installation. Temporary runtime remains in RAM-backed storage. |
| Whole-server reboot recovery | **NOT TESTED** | No reboot was authorized or performed. |
| Owner's personal documents/projects | **NOT TESTED** | Acceptance used synthetic data; no owner conversations or family backups were inspected. |

## Newer source and CI

Integration checkpoint **6373cf2e1de4174b21d633480d6358b256a3d81f** contains the SSH error repair, portable Linux fixture and stalled-response deadline repair. [Exact CI](https://github.com/SamarthRamesha/personal-codex/actions/runs/46820101065). It is **not installed in the accepted app above**. All three hosted jobs passed: backend, frontend and native ARM64 packaging. Its development artifact is a separate candidate, not accepted installed-Mac or persistent-server evidence.

The preceding c5130db failed Linux before its large-output test could start: a synthetic diagnostic exceeded Linux's per-argument limit. The same bytes now travel through an automatically cleaned temporary file. Production SSH behavior was not weakened. All 23 focused policy tests and 53 connection/provider tests passed; the complete local backend run passed 572 of 577, with five explicitly skipped. The source repair distinguishes authentication/identity/forwarding denials from ordinary outages, keeps private SSH details out of reports and retains cancellation/timeout cleanup. A second regression reproduced HTTP headers followed by silence being mislabeled as an incomplete response. The stream guard now preserves its elapsed total timeout without extending the budget.

## Everyday use

1. Open the accepted combined Daily app normally. Its launcher starts its local backend. Normal inference uses installed local models and needs no paid AI service.
2. Choose **Mac · study & conversation → qwen3.5:9b** for university work. Choose **Mac · coding** for projects. The small JARVIS 0.5B model is for light chat; it answered a study question incorrectly in the same-prompt comparison.
3. For JARVIS, keep Tailscale connected and the existing SSH identity usable. Previously consented private settings reconnect automatically. Wait for **JARVIS ready**, then choose **JARVIS · light chat**. Each answer identifies the model and computer that generated it.
4. Choose **Attach file**, select your notes, and ask about a specific page or slide. Inspect the extracted text. Ask for a worked example or a quiz that waits for your answer. Scanned PDFs need OCR/text export; compare complicated equations with the original.
5. Reopen saved conversations from the sidebar. Search, rename, pin or archive them as needed. Quit normally; do not delete the profile to troubleshoot.
6. For coding, open/register a project or create a disposable project under the private Projects folder. Describe a bounded task, review proposed changes, run the project's independent tests and review the delivery. Preserve your own Git history and files.
7. When JARVIS is unavailable, choose the Mac. Previously approved automatic fallback applies only before any answer text on an unreachable/timeout failure. Cancellation and partial answers do not silently switch computers. The installed 14bedbc app predates the improved SSH error classification: a failed SSH sign-in/identity check may look like an outage and use previously consented Mac fallback. Check the answer’s computer label or select Mac explicitly. The repaired source distinguishes these cases, but has not replaced this app. Discovery does not replay questions.

## JARVIS installation and restart

The current runtime is temporary llama.cpp b12857 with Qwen2.5 0.5B, listening only on server `127.0.0.1:8792`. The Mac reaches it through strict authenticated SSH forwarding; no public/LAN inference port or Mac listening tunnel is created.

The **proposed**, not installed, container is `personal-codex-inference`; proposed disk storage is `/DATA/PersonalCodex`, with a dedicated network, one CPU quota, 1536 MiB, 32 tasks, protected model/token and a nonroot inference process. Its normal bridge permits outbound connections. It is not an outbound firewall.

The importer displayed a blank Network field and did not expose the complete critical settings for comparison. Installation stopped before Install, the draft closed, and the temporary model was not stopped. [Exact proposal, conversion blocker and rollback](JARVIS_ZIMAOS_PROPOSAL.md). Reopening Import alone does not resolve this gate. A supported full-configuration verification method or legitimate administrator authentication for the approved system-service alternative is required.

There is currently **no installed Personal Codex container to stop or restart**. Do not select another application's controls. After a verified installation, only the exact Personal Codex app's Stop/Start controls may be used; the approved temporary-runtime rollback remains preserved. Never reboot the whole family server as a troubleshooting step. Temporary RAM storage does not survive a server reboot.

## Backups, restore and failed launch

Use **Settings & connection → Create verified database snapshot**. This integrity-checked snapshot covers stored conversations and attachment text. Back up original documents and external project files separately. The private saved JARVIS credential is separate from database snapshots; keep it private and outside Git.

Restore a verified snapshot into a **new destination**, never over a live or newer database. The developer utility `scripts/restore_database.py` performs the no-overwrite restore; changing the active profile requires a separate reviewed switch. There is no one-click full-system restore claim. The optional encrypted recovery tool has a 64 MiB envelope limit and separate key custody. [Recovery procedure and limits](RECOVERY.md).

If opening fails, retain the error/log, quit only the failing Daily instance and reopen the accepted app. If an older Daily owns the backend port, quit that instance first. Keep the profile, models, snapshots and older working app. Do not reset macOS permissions, delete data or weaken Gatekeeper as a repair shortcut.

Permanent server startup, Safari support, broader app compatibility, notarized distribution, large encrypted recovery and hard storage quotas remain incomplete. No stable-main merge or unrelated server-service change was made.
