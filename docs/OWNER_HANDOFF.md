# Open and use Personal Codex

## The recommended installed Mac app — 2 December 2026

Open **`/Users/macbramesha/Applications/Personal Codex.app`**.

Version **0.2.0, build 4**, Apple Silicon ARM64. Exact application source: **8e6bbbb609e08fc75fffbc155716baad5f62e5e0**. This updated installed app includes the verified SSH authentication, identity, stalled-response deadline and cancellation fixes. The earlier combined Daily app remains untouched for rollback.

[Download the tested Mac release and exact source](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-2026-12-02-8e6bbbb) · [Passing backend/frontend/native CI for that source](https://github.com/SamarthRamesha/personal-codex/actions/runs/46828443222) · [Acceptance receipt](acceptance/2026-12-02-mac-release.json).

**The Mac release has passed essential installed acceptance. The whole Mac + permanent-server vision is not finished:** JARVIS currently works through a temporary model, permanent startup is blocked by unavailable legitimate administrator authentication, and Safari automation remains unsupported. This is an integration prerelease; stable `main` was not changed.

## Everyday use

1. Double-click **Personal Codex.app**. It starts its bundled backend and uses the existing local model installation. Daily use needs no ChatGPT Plus, Codex, Freebuff or paid API.
2. Keep **Mac · study & conversation → qwen3.5:9b** selected for university work and explanations. The provider picker identifies which computer answers. Use **Mac · coding** for demanding project work.
3. For light server chat, keep Tailscale connected and your existing SSH identity usable. Wait for **JARVIS ready**, then choose **JARVIS · light chat**. Every answer records its actual computer and model. The small server model is less capable; it is not the study default.
4. Use **Attach file**, choose your document and wait for extraction. Ask about a specific page or slide, request a worked example or ask for a quiz. Check extracted formulas and cited passages against the original. Textless/scanned PDFs need text/OCR export first. Models can still make mistakes.
5. Use the conversation sidebar to reopen, search, rename, pin or archive chats. They remain after quitting. Select a project and type **remember project decision: ...** to review and save a project note. Inspect project memory in Workspace.
6. For coding, create or register an approved project, describe a bounded task, review the scope and proposed changes, run independent tests and review delivery. The app preserves conflicting user edits; do not approve unrelated file access.
7. Use **Mac automation** for a selected window only. Refresh permissions, choose the window, inspect it and review the proposed action before running it. Keep the target stable while a plan runs. Changed windows, stale observations and cancellation deliberately stop execution. Screen capture/OCR is opt-in. **Safari automation is unsupported in this release; do not rely on that workflow or weaken identity checks.** Other browser/app compatibility is not universally certified.
8. Quit normally before opening another Daily version. Multiple copies should not compete for the default local backend port. A default launch uses the existing `~/Library/Application Support/Personal Codex Daily` profile; the update does not move or replace it. Acceptance used disposable profiles rather than reading owner conversations.

## What passed in this exact installed app

| Area | Evidence |
|---|---|
| Real Mac GUI chat | Qwen3.5 9B streamed the correct 70 Hz Nyquist answer and a contextual 140 Hz follow-up. |
| Real JARVIS GUI chat | Server returned 42 in about 0.5 seconds, correctly attributed to JARVIS. This was a real SSH-connected model. |
| Conversation recovery | Two normal quit/reopen cycles; saved answers, project registration and model/computer labels persisted. Automatic private JARVIS discovery resumed. |
| Study GUI | Native picker imported synthetic PPTX; answer used slide 15, calculated 50 Hz and cited filename/slide. |
| Memory and snapshot GUI | Explicit reviewed project decision saved, retrieved after full restart; verified snapshot count increased from zero to one. |
| Native controls and OCR | All three permissions available before/after restart; **two complete 14-check real disposable-window passes**. One intervening run was invalidated by a test-wait path mistake and possible UI focus interference; it stopped safely and is retained in the receipt. No production guard was relaxed. |
| Packaged regression | 53 connection/provider checks; authentication/host identity/forwarding failures do not masquerade as an ordinary outage. Cancellation, partial output and timeouts retain their policies. |
| Packaged real-model study | 27 checks: PDF/PPTX/DOCX/TXT/Markdown, attribution, follow-up, quiz, stop, isolation and separate restore. This does not certify every document or every answer's accuracy. |
| Packaged coding | Six real-model repair/delivery checks with independent tests; eight scripted cancellation/resume checks. Not arbitrary-project certification. |
| Fallback and reconnection | Ten real Mac/JARVIS checks: actual server answer → actual Mac fallback during client-only simulated outage → actual server answer. No server service was stopped. |
| Startup and cleanup | 12 saved-connection backend checks plus 12 final installed-app lifecycle checks, including parent-exit cleanup and persisted history. Existing Ollama remained live. |
| Recovery | Four memory/isolation/snapshot/new-destination-restore checks; original data preserved. |
| Packaging | All 49 archived regular app entries match installation. Deep strict signing verified after real use. Exact source CI passed backend, frontend and native packaging. |

The previous stale-observation failure did not recur in the completed runs. A root-cause repair is not claimed merely because these runs passed. The diagnostic code reports only disposable-fixture differences, never personal-window content. Broader application compatibility remains limited.

## JARVIS: working now, permanent installation blocked

Current inference is llama.cpp b12857 with Qwen2.5 0.5B, on server loopback port 8792 only. The app uses strict authenticated SSH forwarding and a dedicated inference credential; there is no public model endpoint. Your chats remain on the Mac. Previously consented automatic fallback can use Mac inference before an answer starts on an eligible unreachable/timeout failure; partial answers, cancellation and authentication/identity failures do not silently switch computers.

**The runtime lives in RAM-backed `/var/tmp/Personal-Codex` and disappears after a server reboot. No reboot-persistent service is installed.** A whole-server reboot was neither authorized nor performed.

Read-only checks found ZimaOS 1.6.2, no writable protected durable application destination, no active user service manager/lingering, and `sudo -n -l` requiring a password. The reviewed old importer could not expose the complete isolation configuration before installation; repeating it would not resolve verification. Native YAML editing is a newer ZimaOS feature, and a whole-server OS upgrade is outside this application's scope. No family containers, storage permissions, networking or server services were changed.

The exact remaining owner-only dependency is an **authorized JARVIS administrator privately authenticating the already approved dedicated-service installer**. The prepared local wrapper is `outputs/jarvis-live-2026-11-30/Complete approved JARVIS installation.command` under the original task folder. No password guessing, Docker-group/socket access or privilege bypass was attempted. Before an administrator runs it, revalidate destination absence, installer/unit hashes, resources and current temporary-process identity; preserve all family storage. Review [the server proposal and rollback](JARVIS_ZIMAOS_PROPOSAL.md). Administrator authentication must stay out of chat.

## Installation, privacy and recovery

The owner machine already has the tested app at the path above. For a new installation, download the ARM64 ZIP and checksums, verify them and extract the complete app before opening it. Existing Python 3.11+ and Ollama/local models are required; the 5.8 MB app archive does not bundle Python or model weights. No new model or paid service is required on the prepared Mac. This local build is signed but **not notarized**; keep Gatekeeper and macOS protections enabled. The owner must manually approve only this app's Accessibility/Screen Recording permissions when required by macOS.

**Settings & connection → Create verified database snapshot** makes an integrity-checked database backup. Original documents, external project repositories, models and the separate private saved JARVIS connection file require their own backups. Never upload the profile or credential files to GitHub.

Restore a snapshot into a **new destination**, never over a live/newer database, with `scripts/restore_database.py`; retain the original profile. The encrypted recovery utility has a 64 MiB envelope limit and separate-key custody. No large-scale/full-machine recovery or automatic off-device backup is claimed. See [recovery procedure and limits](RECOVERY.md).

For rollback, quit the new app and open the preserved **`/Users/macbramesha/Applications/Personal Codex Daily (Mac + JARVIS).app`**, source14bedbc, build3. Keep the profile and verified snapshots; do not delete data, reset permissions or stop unrelated services. The older app predates the SSH failure-classification repair: inspect the actual answer computer label or explicitly choose Mac if SSH authentication fails. Original Daily, Automation Preview and Safari diagnostic copies remain preserved and are not the recommended daily entry point.

## Release checksums

| File | SHA256 |
|---|---|
| `Personal-Codex-ARM64-8e6bbbb.zip` | `b84edff81c076395e648fef27af256786f3ed2b1dfef7f551e587ffb7c7c5991` |
| `Personal-Codex-source-8e6bbbb.zip` | `830f595bfc6cbf9a0cbd6dc53ab4d769ab1d4580e2bb3b2332521e0cad3273f4` |

Not completed: permanent JARVIS installation/reboot acceptance, Safari browser acceptance, universal autonomous app control, notarized distribution, hard whole-volume quotas and larger encrypted recovery. The tested Mac release is usable independently of those unfinished items.
