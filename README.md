# Personal Codex

[![Verify Personal Codex](https://github.com/SamarthRamesha/personal-codex/actions/workflows/verify.yml/badge.svg?branch=personal-codex%2Fcodex-integration)](https://github.com/SamarthRamesha/personal-codex/actions/workflows/verify.yml)

A private AI workspace for your Mac: talk to local models, study your documents, and review coding changes in isolated projects. Conversations, extracted study text and project memory stay in your local profile. An optional private home server can answer selected conversations.

**No ChatGPT Plus, Codex, Freebuff or paid AI API is required for everyday use.** Python, Ollama and model weights are separate prerequisites; the app is not a self-contained model distribution.

[Download releases](https://github.com/SamarthRamesha/personal-codex/releases) · [Everyday guide](docs/DAILY_USE.md) · [Installation and rollback](docs/OWNER_HANDOFF.md) · [Known limitations](docs/LIMITATIONS.md)

## What it does

- **Local chat:** stream, stop and regenerate answers; switch installed models; search and reopen saved conversations.
- **Study:** attach PDF, PPTX, DOCX, TXT or Markdown; ask for explanations, worked mathematics, revision notes or quizzes. Supported extracted passages retain page/slide references.
- **Project memory:** explicitly review and save decisions for a project, then inspect the context available to later tasks.
- **Coding:** register or create a project, work in a scoped Git worktree, run reviewed tests, repair failures and review delivered changes. Conflicting user edits are preserved.
- **Mac controls and OCR:** inspect a selected window, review an action and verify its result. Screen capture is optional; protected fields and recognized unsafe targets are refused.
- **Optional private inference:** connect through verified SSH or private Tailscale HTTPS, see which computer answered, and opt into eligible Mac fallback.
- **Recovery:** create integrity-checked database snapshots and restore into a separate destination.

These capabilities have bounded synthetic and real-model acceptance tests. They do not guarantee correct model answers, arbitrary-project success or universal app compatibility. **Safari automation is unavailable.**

## Screenshot

![Real local Qwen study answer with rendered mathematics and a table](docs/images/local-study.png)

Captured from the actual0.2.1 native application using a disposable local-only profile and a synthetic study question. No personal conversations or documents are shown.

## Supported platform and requirements

| Requirement | Support |
|---|---|
| Desktop | Apple Silicon ARM64; macOS14+ build target. Actual owner-machine acceptance: macOS26.6, M3,16GB RAM. Other Mac versions and Intel desktop distribution are not certified. |
| Python | Python3.11+ installed from [Python.org](https://www.python.org/downloads/macos/) or Homebrew. The launcher checks standard `/opt/homebrew/bin/python3` and `/usr/local/bin/python3` locations. |
| Local inference | [Ollama for macOS](https://ollama.com/download/mac), opened once, with its command available and at least one downloaded local model. |
| Memory/storage | Size these for your chosen model and projects. The tested study model is Qwen3.5 9B on16GB RAM; its published download is about7.6GB. The app ZIP excludes those weights. Keep additional free space for worktrees and snapshots. |
| Coding tools | Git/Xcode Command Line Tools; Node/npm for projects that use them. Dependency downloads and execution require review. |
| Home server | Optional. A previously authorized private authenticated inference service and existing SSH/Tailscale access are required. No access to the maintainer's server, keys or data is needed. |

Linux backend/CI tests do not establish a supported Linux desktop application. Windows desktop distribution is not certified.

## Install and start

1. Install Python and Ollama from the official links above. Open Ollama and choose local inference; a cloud account is not needed.
2. Download a local model. The tested study default is [Qwen3.5 9B](https://ollama.com/library/qwen3.5:9b):

   ```sh
   ollama pull qwen3.5:9b
   ```

   This downloads several gigabytes. Existing installed local models also appear in Personal Codex; no model is downloaded automatically by the app.
3. From [Releases](https://github.com/SamarthRamesha/personal-codex/releases), download the tested ARM64 app ZIP and its `SHA256SUMS.txt`. Check the app ZIP with `shasum -a 256 <downloaded-zip>` and compare its entry. Download the source separately if wanted.
4. Extract the complete **Personal Codex.app** and put it in your Applications folder. Quit an older Daily copy before opening the new one. Keep the older app and a snapshot until the update is verified.
5. Open **Personal Codex**. Its launcher starts the local backend, authenticates from an owner-only profile and lists existing Ollama models. Choose **Mac · study & conversation → qwen3.5:9b**, then send a message.

The build is **locally ad-hoc signed, not Developer-ID notarized**. macOS may refuse an unidentified publisher. Do not disable Gatekeeper, remove security attributes or change system protections to make it launch. Trusted public distribution remains limited until an authorized Developer-ID/notarization process is available.

The profile uses `~/Library/Application Support/Personal Codex Daily` for compatibility with earlier releases. A clean installation needs no existing profile, development checkout, private server settings or paid subscription.

## Everyday use

- **Chat:** type a message; Enter sends and Shift+Enter adds a line. The response shows its model and computer. Use Stop for an unwanted generation; partial text is retained with its status.
- **Study:** choose **Attach file**, wait for extraction and ask about a specific page or slide. Inspect extracted formulas and citations against the original. Textless/scanned documents need a text/OCR export; unsupported or damaged files are reported honestly.
- **Continue:** choose a saved chat in the sidebar. Search, rename, pin or archive it. Normal quit and restart preserve stored conversations and attachment text.
- **Remember:** select a project and type `remember project decision: ...`; review the note before saving. Project memory is scoped, not automatic training on your files.
- **Code:** create/register an approved project, state a bounded task, review its scope and changes, run independent tests and review delivery. Do not approve unrelated repository access.
- **Automate:** use **Mac automation** only after manually granting this exact app's Accessibility and, when wanted, Screen Recording permissions. Keep the selected target stable while a reviewed plan runs. Changed windows, stale observations, protected controls and cancellation stop execution.
- **Back up:** use **Settings & connection → Create verified database snapshot**. Back up original documents, external repositories, models and private connection credentials separately.

## Optional Mac + home server

The Mac remains the default and stores your chats. Connecting a private server does not send a conversation until you select that provider and approve context sharing. Each answer records where it ran.

In Settings, enter your own `ssh://existing-user@Tailscale-IP` or approved private HTTPS inference address and dedicated inference credential. SSH keeps host-key verification enabled, opens no Mac listening tunnel and runs no remote shell. Standard SSH identities are supported; an optional existing private key can be selected inside your `.ssh` folder. Keys are not created, uploaded or unlocked by the app. Previously configured owner installations remain compatible.

Fallback is explicit: an eligible unreachable/timeout failure **before any answer starts** may use a valid Mac model if consent permits. Authentication/identity failures, cancellation and partial answers do not silently switch computers. Discovery does not replay your questions.

The maintainer's JARVIS integration has produced real streamed answers. Its current0.5B model is intended for light chat, not the Mac9B model's study workload. **That server deployment is temporary/RAM-backed and does not survive reboot.** Permanent storage/startup is blocked by unavailable legitimate administrator authentication; no family services or networking were changed. Public users must supply their own separately approved service. [Connection details](docs/JARVIS_CONNECTION.md) · [Deployment boundaries](DEPLOYMENT.md)

## Privacy and security

- Local inference uses your Mac's loopback Ollama. The local-first profile rejects cloud providers and has no silent cloud fallback or telemetry.
- Optional server inference sends only selected conversation context and attached excerpts under explicit consent. Credentials stay in memory or a separate private owner file; they do not belong in provider rows, model context, Git or release archives.
- Imported text and model outputs are untrusted. Code changes, execution and Mac actions remain scoped and reviewed. This is not a complete hostile multi-user sandbox or a guarantee against prompt injection.
- Protected/recognized credential fields are omitted from window observations; capture is separately approved. macOS permissions are granted by the owner, not the app.
- Restores use a new destination. Storage admission is not a whole-volume quota. Encrypted recovery has a64MiB envelope limit and separate-key custody; no automatic off-device/full-machine recovery is claimed.

Read [SECURITY.md](SECURITY.md), the [threat model](docs/THREAT_MODEL.md) and [recovery procedure](docs/RECOVERY.md). Report private security details privately rather than including credentials in an issue.

## Troubleshooting

| Symptom | Next step |
|---|---|
| Python missing/too old | Install Python3.11+ at a supported standard location and reopen. The launcher skips an incompatible candidate rather than masking a later compatible one. |
| Ollama/model unavailable | Open Ollama, verify `ollama list`, and download/select a local model. A first answer may wait for model loading. |
| Backend port occupied | Quit another Personal Codex/Daily instance normally. Do not kill unrelated services or remove the profile. |
| Permissions show unavailable | Check the exact app entry in System Settings, then **Check permissions**. Only the owner can approve OS grants. No Terminal/Codex permission workaround is needed. |
| JARVIS cannot authenticate | Verify your own existing SSH key/agent and known host privately. Do not paste passwords or keys into chat. A sign-in/identity error is not an ordinary outage. Select Mac explicitly while investigating. |
| Interrupted answer/task | Inspect the saved status and partial work. Resume or regenerate explicitly; do not assume a request was replayed. |
| Damaged configuration/startup failure | Keep the error and original profile, close only the failing instance and use the preserved previous app. Restore a verified snapshot into a separate destination. |

For uninstall, quit the app and move only its app bundle to Trash. Keep the profile, snapshots, projects, credentials and Ollama models until you have separately reviewed their backup/removal. Do not clear user data merely to troubleshoot.

## Development

Use `personal-codex/codex-integration`; stable `main` is not automatically promoted. A fresh checkout needs Python, Node/npm, Rust/Cargo and Xcode tools for native builds.

```sh
PERSONAL_CODEX_DATA=/absolute/path/to/a/new/disposable-directory PERSONAL_CODEX_HTTP_TESTS=1 python3 -B -m unittest discover -s tests -v
cd desktop
npm ci --ignore-scripts
npm test
npm run build
cargo test --locked --manifest-path src-tauri/Cargo.toml -j 2
npm run tauri -- build --ci --bundles app -- --locked
```

Run tests only in new disposable profiles. Native permission/live-model checks require the real Mac and existing models; injected CI responses are not live inference. Optional encrypted-recovery tests use `requirements-recovery.txt`. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [documentation index](docs/README.md).

## Architecture

```mermaid
flowchart LR
  UI[Mac app] -->|authenticated loopback| API[Local Python backend]
  API --> DB[(Owner profile: chats, memory, study text)]
  API -->|loopback| Models[Local Ollama models]
  API -->|reviewed scope| Code[Isolated Git task worktrees]
  API -->|optional verified SSH or private HTTPS| Peer[Private home-server inference]
  UI -->|owner permission and action review| Native[Selected-window controls and OCR]
```

## Releases, limits and license

Releases include an ARM64 app, matching source, SHA256 checksums and acceptance/usage notes. Verify the source commit in release metadata; a green CI build alone is not installed GUI or live-server acceptance. Keep a rollback app and database snapshot. No automatic trusted-update channel is provided.

[Current limitations](docs/LIMITATIONS.md) include unsupported Safari, unverified platform coverage, non-notarized distribution, temporary JARVIS startup, larger encrypted recovery and hard storage quotas. Historical implementation records are [archived separately](docs/history/README.md).

**License:** no repository license has been supplied. This release does not assign new legal terms. Bundled dependencies retain their own terms in [third-party notices](THIRD_PARTY_NOTICES.txt); separately downloaded models have their own licenses. No model weights or owner private configuration are included in the app archive.
