# Personal Codex for everyday use

## Use the accepted Mac + JARVIS app

On the prepared Mac, open **Applications in your home folder → Personal Codex**. This is the recommended installed application, version0.2.0/build4, exact source8e6bbbb609e08fc75fffbc155716baad5f62e5e0. The previous combined Daily app is preserved for rollback. The Safari Acceptance copy is not recommended. [Current owner guide and acceptance](OWNER_HANDOFF.md).

For a matching download, use the [accepted ARM64 release and source](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-2026-12-02-8e6bbbb) and verify its included checksums. [Exact acceptance and remaining limits](OWNER_HANDOFF.md)

1. **Open and chat.** Double-click Personal Codex.app. Its launcher starts its local backend and finds your installed Ollama models. Normal use does not require Terminal, Codex or a paid AI service. Allow the chosen model time to load for its first answer.
2. **Choose the Mac model.** At the bottom of a conversation, choose **Mac · study & conversation**, then **qwen3.5:9b**. This is the stronger accepted study model. Choose **Mac · coding** for project work. No additional model is downloaded automatically.
3. **Choose JARVIS.** With Tailscale connected and the existing SSH identity usable, wait for **JARVIS ready**, then choose **JARVIS · light chat**. Previously consented connection settings reconnect in the background. This smaller0.5B model is for lighter questions. Each answer says which computer and model produced it.
4. **Study slides or documents.** Choose **Attach file**, select a PDF/PPTX/DOCX/TXT/Markdown file, and ask a specific question such as “Explain slide3, then give me one worked example.” Expand the attachment to inspect its extracted text. Ask for a quiz and request that it wait for your answer. Scans without a text layer need OCR/text export; complex layouts and equations may need comparison with the original.
5. **Continue later.** Quit normally. Reopen Personal Codex.app and choose a saved conversation in the sidebar. Its messages and stored attachments remain available. Use the search field to find a conversation; the conversation controls offer rename, pin and archive/restore.
6. **If JARVIS is offline.** The Mac model remains usable. With saved fallback consent, an unreachable/timeout failure before any answer text can use the Mac automatically. Partial answers, cancellation and TLS errors do not silently switch computers. This updated app distinguishes SSH authentication, host-identity and forwarding denials from ordinary outages; those failures do not silently trigger Mac fallback. Each answer retains its actual computer label. Background discovery checks for JARVIS again without replaying your questions.
7. **After a server reboot.** The original temporary runtime disappears and has no autostart. Permanent startup is a separately reviewed installation; check the latest release's actual server acceptance before relying on it. [Current deployment proposal and verification gates](JARVIS_ZIMAOS_PROPOSAL.md). Do not reboot the family server merely to troubleshoot Personal Codex.
8. **If opening fails.** Keep the error message. Quit only the failing Daily instance and reopen the accepted app; if another older Daily owns the same backend port, quit that instance first. Do not remove the data folder or reset permissions as a first step. For recovery, use **Settings & connection → Create verified database snapshot** and restore into a separate location. Back up external projects/original documents separately. The saved private server credential is separate from a database snapshot. [Recovery instructions](RECOVERY.md)

The Mac automation panel requires this exact app's owner-granted permissions. Two complete fourteen-check real native/OCR fixture runs passed in this exact new app; a separate test-interference run stopped safely and is recorded in the acceptance receipt. Safari automation is currently unsupported and fails closed when its window cannot be verified. Successful fresh-window creation or refresh does not prove that a reviewed browser action completed. Keep macOS security controls enabled.

## Developer candidates and local builds

The instructions below build or download a separate candidate. They do not supersede the recommended Personal Codex build4 unless separately accepted.

## Open it on your Mac

1. On the [integration builds page](https://github.com/SamarthRamesha/personal-codex/actions?query=branch%3Apersonal-codex%2Fcodex-integration), open a successful run with the Daily package. Download its ARM64 artifact, unzip it, then unzip `Personal-Codex-Daily.zip`.
2. Keep **Personal Codex Daily.app** in a separate folder, alongside any older candidate. Use macOS 14 or newer, Python 3.11 or newer from python.org or Homebrew, and Ollama with a model already installed. If Ollama is in Applications but the launcher's startup message cannot find it, open Ollama and follow its normal command-line installation prompt, then reopen Personal Codex Daily.
3. Double-click **Personal Codex Daily.app**. It uses a separate **Personal Codex Daily** profile in your user's Library under Application Support. It uses an existing verified loopback Ollama service when available and stops only processes it started. Give the model time to load on the first question.

The package is ad-hoc signed. If macOS blocks the download, use the [local build instructions](GETTING_STARTED.md). Keep Gatekeeper enabled. For artifact checksums and the separate Terminal launcher, see the [owner testing guide](FINAL_TESTING_GUIDE.md).

If you need the Daily layout from a local build, run this after the regular native app builds, from the root of the matching source tree. Choose a new destination.

```sh
bash scripts/package_mac_daily.sh \
  "desktop/src-tauri/target/release/bundle/macos/Personal Codex.app" \
  "$HOME/Desktop/Personal Codex Daily.app"
```

## Chat and study

- Start a new conversation, choose a model, and type a question. Try **qwen3.5:9b** if installed. Switch to **llama3.2:3b** for lighter chat if it is installed. Personal Codex uses your installed models and requires no paid subscription.
- Choose **Attach file** in a personal chat and select a PDF, PPTX, DOCX, TXT, or Markdown file. The file stays local. Expand the attachment below the chat to see the extracted text or remove it from future turns. Removal leaves the original file and previous answers in place. Attachments added when a coding project is selected are available to that project.
- Ask for a specific page or slide, then ask for a worked example or a quiz that waits for your reply. For a long deck, study it in sections. Chat sees selected excerpts of up to four recent attachments per scope, and extraction is bounded to 48 pages or slides and about 12,000 characters per file. A scan with no text layer needs a locally OCR'd or text-exported copy.
- Open a saved conversation from the sidebar to continue later. Use **Workspace** for file changes, tests, and delivery, and choose **Use my private Projects folder** when creating a disposable project. To find Calculator from chat, type **Open Calculator** and review the exact app before confirming. The Mac automation panel is available for more involved operations. When a project is selected, type **Remember this project decision: ...** to review a note before saving it.

## Recover or go back

If launch fails, read the on-screen error or choose **Show Log in Finder**. If Ollama reports a model error, try another installed model. For a backup, use **Settings & connection → Create verified database snapshot**. That snapshot covers the database, including conversation attachments. For project files and full recovery, see the [recovery guide](RECOVERY.md).

To roll back, quit the candidate and reopen the previous app with its original launcher and profile. Keep the Daily profile and any older profile in place. Restore snapshots into a separate location.

## Candidate integrity and isolated checks

New Daily candidates suppress Python bytecode writes inside their signed runtime. Earlier builds could pass the initial signature check and then fail it after launch because cache files were added. Keep an older working copy/profile intact and test a fresh candidate separately; do not remove files or re-sign the working app as a workaround. Hosted acceptance now checks the signature after backend use as well as before launch.

For developer acceptance alongside an existing Daily instance, the launcher accepts explicit `PERSONAL_CODEX_DAILY_DATA_DIR` (absolute, owner-only directory) and `PERSONAL_CODEX_DAILY_PORT` (1024–65535) environment settings. Its normal double-click defaults remain unchanged. The source launcher also accepts `--backend-port`. Never point a test at the owner's existing profile or stop another listener.

DOCX/PPTX extraction preserves common Office Math fractions, powers, subscripts and roots in readable text. Unsupported equation structures are marked “equation requires visual review”; compare these with the original slide or document. This is not complete Office equation or layout fidelity.

The Daily child now watches the exact launcher parent so an abrupt outer-launcher exit closes only its owned backend/UI. Two isolated crash/restart checks passed; normal double-click/reopen visual acceptance remains separate. [Latest acceptance matrix](DAILY_ACCEPTANCE.md)
