# Personal Codex — everyday use and recovery

## Current installation,3December2026

Personal Codex0.2.1/build5 is installed at `~/Applications/Personal Codex.app`. Application source: `83f063113bd2bdc970760c2ed0904eedcd38ec72`. [Exact-source CI passed](https://github.com/SamarthRamesha/personal-codex/actions/runs/47025025993).

**Acceptance is still pending for native controls/OCR in this changed signed build.** Mac and JARVIS chat, study/coding, recovery and packaged lifecycle checks passed. The previous accepted0.2.0/build4 app is preserved for rollback. Do not infer final acceptance from CI alone. [Current QA matrix](QA_0.2.1.md) · [Machine-readable receipt](acceptance/2026-12-03-professional-qa.json).

## Use it

1. Open Personal Codex.app. It starts its bundled backend and uses existing Python3.11+, Ollama and installed models. Normal use needs no Codex/ChatGPT/Freebuff subscription or paid API. First answers can take time while a model loads.
2. Choose **Mac · study & conversation → qwen3.5:9b** for serious study. Use **Mac · coding** for demanding project work. No model is downloaded automatically.
3. For light server chat, keep the private network and existing SSH identity usable. Wait for **JARVIS ready**, then select **JARVIS · light chat**. Each answer identifies the actual computer/model. This small server model is less capable than the Mac study model.
4. Choose **Attach file** for PDF/PPTX/DOCX/TXT/Markdown. Wait for extraction, then ask about a specific page/slide, worked example or quiz. Inspect extracted text and check citations/equations against the original. Scanned PDFs without text require separate OCR/text export.
5. Use the sidebar to return to saved chats, search, rename, pin and archive. Quit normally to continue later. Conversations and attachments stay in the profile. Project memory is saved only through the reviewed project-decision flow.
6. For coding, create/register an approved project, describe a bounded task, review the proposed scope and delivery, and independently test the result. Existing conflicting user edits are protected, but model-generated work still needs review.
7. Mac automation is selected-window and reviewed. Grant only this exact app's required permissions manually; inspect its controls and approve the plan. Changed windows, stale observations and cancellation stop actions. **Safari is disabled.** Other browser/app compatibility is experimental, not universal autonomous control.
8. Open one Daily version at a time. Default use retains `~/Library/Application Support/Personal Codex Daily`; this update does not move or replace that profile. Release acceptance used disposable profiles instead of opening owner conversations.

## If the private server is unavailable

Previously consented Mac fallback is allowed for eligible unreachable/timeout failures before answer text starts. Authentication, host identity, TLS/security failures, cancellation and partial responses do not silently switch computers. Read each answer's computer label. You can explicitly select Mac at any time. Automatic discovery checks for the server again without replaying questions.

JARVIS currently works through a temporary RAM-backed inference runtime; it **will not survive a server reboot**. Permanent protected storage/autostart still requires legitimate administrator authentication. No server reboot or family-service modification was performed. The reviewed proposal is [here](JARVIS_ZIMAOS_PROPOSAL.md). Never send an administrator password or SSH passphrase in chat.

For new users, JARVIS is optional. Configure your own private server endpoint and dedicated inference credential; ordinary SSH identities/agent are supported, or choose an existing private identity under advanced settings. Owner-specific network settings and credentials are not included in the download.

## Save and recover

Use **Settings & connection → Create verified database snapshot**. That covers the database, including stored conversation attachments. Back up original documents, external repositories, models and the separate private server settings/credentials separately. Never upload your profile or tokens.

Restore into a **new destination**, never over a live/newer database. Keep the original profile and the snapshot. See [recovery instructions](RECOVERY.md). Encrypted recovery has a64MiB envelope cap; full-machine/off-device backups and hard whole-volume quotas are not provided.

## Roll back without deleting data

Quit Personal Codex. The previous accepted0.2.0/build4 app was preserved under this task's `outputs/professional-qa-2026-12-03/quarantine/rollback/Personal Codex 0.2.0 build4.app`. Open that complete bundle to return to the previous version. Keep the existing profile, original documents and database snapshots. Do not reset macOS permissions or delete the data folder as a troubleshooting step. The local INSTALL_RECEIPT.json records exact paths and verified app preservation.

The four older Daily/JARVIS/Safari app copies are also preserved under the same quarantine tree. No app or data was permanently deleted, and moving these items recovered no disk space. They are not daily entry points. Original models, credentials, profiles, projects, previous source history and unrelated applications remain intact.

## Download and platform limits

The0.2.1 ARM64 release is prepared at [the release page](https://github.com/SamarthRamesha/personal-codex/releases/tag/personal-codex-v0.2.1); publication follows final installed acceptance. Verify its SHA256SUMS before extracting the complete app. Python3.11+, Ollama and model weights are separate prerequisites. Local source builds require the development toolchain described in the README.

The build is ad-hoc signed, **not Developer-ID notarized**. Keep Gatekeeper and OS protections enabled. Only Apple Silicon/macOS has desktop acceptance; macOS14+ is the deployment target, and the actual owner test machine is macOS26.6/M3/16GB. Other platforms/versions are not certified. No trusted automatic updater or project redistribution license is provided. Dependency notices remain included.
