# Mac + JARVIS Daily release — 30 November 2026

> Current result: [1 December combined-app acceptance](MAC_JARVIS_ACCEPTANCE_2026_12_01.md) supersedes earlier pending native/GUI status. Historical measurements below remain scoped to their original builds.

The combined Daily app supports real local Mac work and selectable private JARVIS inference. **The permanent two-computer deployment is incomplete:** administrator authentication is unavailable for the already-approved protected-storage/service installation. The temporary server model disappears on a JARVIS reboot. Mac study/chat/coding remains independent.

## Open and use it

On the prepared owner Mac, use `~/Applications/Personal Codex Daily (Mac + JARVIS).app`. Quit other Daily versions before opening it. The original Daily and Automation Preview are preserved. Downloadable integration artifacts are [on GitHub](https://github.com/SamarthRamesha/personal-codex/releases); match the release's exact source commit and checksum file. Builds are ARM64, ad-hoc signed and not notarized; keep macOS security enabled. Installed Python 3.11+, Ollama/models and macOS 14+ are required.

- Choose **Mac · study & conversation** for university work, **Mac · coding** for projects, or **JARVIS · light chat** for the much smaller server model. Replies name their actual model and computer.
- Use **Attach file** for PDF/PPTX/DOCX/TXT/Markdown, then ask about a specific page/slide, examples or a quiz. Reopen conversations from the sidebar.
- Previously consented private connection settings reconnect automatically. Tailscale and the existing usable SSH identity are required. The app does not unlock/reset keys. Background discovery retries about every 30 seconds without replaying inference.
- Approved local fallback applies to an unreachable/timeout failure before answer text. Partial answers, cancellation, malformed output and authentication/TLS errors do not silently switch computers.

## What was tested

| Workflow | Result | Exact scope |
|---|---|---|
| First launch/authentication | PASS | Separate installed combined app and synthetic profile; bundled backend, owner authentication, real Ollama discovery |
| Conversation/follow-up | PASS | Real GUI JARVIS context replies 56 → 112 → 56; real GUI Mac Qwen Nyquist answer 50 Hz |
| Study/quiz/persistence | PASS | 27 live packaged private-hybrid checks, five file formats, references, feedback, cancellation/regeneration, attachment isolation and restore |
| Coding/delivery | PASS | Real Mac Qwen repaired a disposable calculator; independent test passed; reviewed delivery; 30.87 seconds |
| Native Accessibility/OCR | REVIEW REQUIRED | Original Daily's 12 accepted native/OCR checks are preserved. The separate combined app needs its own acceptance; consult final release notes for the latest result. |
| Safari isolated window | NOT ACCEPTED | Source repair and in-memory safety tests exist; final live browser acceptance remains separate |
| JARVIS/model attribution | PASS | Real installed-GUI server reply and attributed saved history; no Connect click on final automatic startup |
| Real outage/fallback | PASS | Only the approved temporary model was stopped; app started offline and answered through real Mac Qwen |
| Automatic server recovery | PASS | Owned model restarted; automatic discovery and another real server answer; 14 live checks total |
| Quit/restart | PASS | Owned listener closes, saved GUI chats reopen, JARVIS automatically becomes ready; extracted archive passed 12 startup/persistence checks |
| Permanent service/reboot | BLOCKED / NOT TESTED | `sudo -n` required authentication before root changes; no real reboot performed |
| Database recovery | PASS | Synthetic isolated snapshot/restore and prior encrypted recovery checks; production-scale recovery remains open |
| Independence from paid services | PASS | Tested chat/study/coding uses installed Ollama/private runtime, without a paid cloud account |

Backend regression checkpoint: 567 discovered, 562 passed, five skipped. Core integration [CI passed at 9346e47](https://github.com/SamarthRamesha/personal-codex/actions/runs/46448378905). The subsequent fixture focus change at `6062149` adds an in-memory regression proving activation cannot bypass the approved observation; the production guard remains unchanged. A later launcher repair replaces Foundation's extended-attribute lookup with POSIX owner/type/mode validation after a real startup hang; five real binary checks cover a valid private directory and rejection of a shared directory, symbolic link, ordinary file and missing path. Use the release's exact CI receipt for the final candidate.

## Practical limits and rollback

Attachments are limited to 12 MB, 48 pages/slides and about 12,000 extracted characters per file. Chat uses selected excerpts rather than an unlimited whole book. Common Office equations preserve readable structure; complex equations/layouts need review. Scanned PDFs without a text layer need an OCR/text-exported copy. The server 0.5B model is for light chat; it is not equivalent to the Mac 9B model or accepted for coding.

The short GUI JARVIS answer took 1.2 seconds; the Mac study answer took 13.1 seconds. These are different prompts, model sizes and load states, not a hardware ranking.

Use Settings to create verified database snapshots and separately back up original documents/project files. To roll back, quit the combined app and reopen the preserved original Daily, retaining the current profile. Restore snapshots into a separate location, never over newer live data.

The server stays nonroot on `127.0.0.1:8792` behind authenticated, strictly verified SSH. No Docker, family containers, firewall, Tailscale configuration or authentication controls were changed. Only an already-authorized administrator who can authenticate should run the exact reviewed persistent installer. No password guessing/reset or alternate privilege route is part of this release.
