# Mac + JARVIS connection — 30 November 2026

> Current result: [1 December combined-app acceptance](MAC_JARVIS_ACCEPTANCE_2026_12_01.md) supersedes earlier pending native/GUI status. Historical measurements below remain scoped to their original builds.

## Integration-branch reliability update — 1 December

The backend now distinguishes SSH authentication, server-identity verification and forwarding-policy denials from an unavailable model port. Those security failures revoke automatic fallback consent; an ordinary unreachable model still permits previously approved Mac fallback. Unknown SSH failures stop with a generic error rather than silently switching computers. Private SSH diagnostic text is drained into bounded process memory and never returned to the UI or written to logs.

Nine new local-process regressions cover those distinctions, large diagnostic output, cancellation and timeout cleanup without making failed SSH login attempts. All 52 focused JARVIS/provider tests passed with local HTTP fixtures enabled. These source changes do **not** change the already accepted installed app at `14bedbc` or establish permanent JARVIS deployment. That installed build can still misclassify an SSH authentication/identity failure as an outage and use previously consented Mac fallback; check each answer’s computer label or explicitly choose Mac. Do not describe this repair as installed. Use the current acceptance report for actual installed results.

### Stalled-body deadline repair — 2 December

A real local-process fixture reproduced a separate race: SSH's own timeout closed a response after HTTP headers but before a body frame, just before the stream watchdog woke. The adapter incorrectly reported an incomplete frame instead of a timeout. Closing the stream guard now checks the elapsed total deadline while preserving any existing cancellation reason. No timeout budget, identity check or fallback consent was widened. The new regression fails before the repair; all 53 focused connection/provider tests pass afterward. Installed-app and permanent-server status remain separate from this source repair.

## Actual server result

The owner approved a temporary, nonroot deployment. JARVIS now runs official llama.cpp b12857 CPU binaries and the official Qwen2.5-0.5B-Instruct Q4_K_M model. A real application-adapter request streamed “6 multiplied by 7 equals 42.” It delivered ten text chunks in 0.963 seconds; first text arrived in 0.673 seconds. This is real server inference, not a mocked model response or a CI claim.

A subsequent warm server-side measurement reported 34.96 output tokens/second, 0.399 seconds total for the short question, and about 597 MiB resident process memory. These small-prompt measurements do not establish performance on long study/coding tasks. The server's 0.5B model has much less capacity than the Mac's default 9B model. Keep the Mac model for demanding interactive work.

**Temporary deployment:** only `/var/tmp/Personal-Codex` was created. This ZimaOS directory is RAM-backed and disappears on reboot. No durable installation, autostart or disaster recovery for this runtime is claimed. The scoped protected-storage/system-service installer was approved, but `sudo -n` required a password before any privileged changes. The owner does not know that password. Administrator authentication remains a blocker; no bypass or password reset was attempted. Docker access is still unavailable to the ordinary SSH account; no sudo, group membership, container, family application, firewall or Tailscale configuration was changed.

## Connection and safety

Daily's `private-hybrid` workstation mode preserves local chat, files, projects and Ollama. It adds an explicitly selected private inference provider. The original `offline` launch mode still rejects remote providers.

- **SSH:** `ssh://existing-user@Tailscale-IP` uses the existing `~/.ssh/personal_codex_jarvis_2026` identity, strict known-host verification, no remote shell/command, no agent forwarding, and SSH stdio forwarding to the fixed server loopback port 8792. It creates no Mac listener and no public port. Encrypted SSH is the working JARVIS path; HTTPS is not needed for this path.
- **HTTPS:** an approved `https://device.tailnet.ts.net` inference gateway is also supported. System TLS trust and hostname verification remain enabled; DNS addresses are checked and pinned to Tailscale ranges. No redirects or public IPs are accepted. This alternative has simulated regression coverage, not actual JARVIS deployment acceptance.
- The server requires a dedicated inference credential. Raw credentials never enter provider rows, message rows, source archives or reports. Entered credentials remain in backend memory. An installation may separately supply an owner-only `jarvis-connection.json` in its data profile; “Connect saved JARVIS” reads it without exposing the credential to the frontend. Database snapshots do not back up this credential file.
- A connection requires explicit consent to send selected conversation context and attachment excerpts to the private computer. Registering a model does not send a conversation. Mac remains the initial/default provider.
- Automatic Mac fallback is enabled only with the connection's fallback option, for an unreachable/timeout failure before any answer text, and only to a valid enabled local model. Cancellation, partial answers, malformed output and authorization errors do not silently switch computers. The saved message records its actual model, computer and fallback origin. An explicit local retry remains available after other failures.
- Quit clears live credentials. On the next launch, a previously consented owner-only saved connection reconnects automatically in the background. Discovery retries about every 30 seconds without resending questions. Explicit Disconnect pauses this until the next app restart. Mac startup does not wait for JARVIS. This never resets conversations or restarts JARVIS services.

## Everyday use

1. Open the separate integrated Daily candidate/installation named in the latest handoff. The previous working Daily remains available for rollback.
2. With a previously consented private connection file, wait for JARVIS to become available automatically. For a first/manual connection, open Settings → JARVIS, check the context-sharing consent, then choose **Connect saved JARVIS** or enter the private address and dedicated inference credential.
3. Select `jarvis · qwen2.5-0.5b-jarvis` in the chat provider selector. Send a question. Each new assistant message identifies its actual computer and exposes recorded inference measurements.
4. Select an Ollama/Mac provider for the stronger local model. Existing conversations remain in the same local profile.
5. If JARVIS has rebooted, its current temporary service must be recreated through the approved deployment path. Local Mac inference remains independent.

## Provenance and remaining acceptance

Runtime archive SHA256: `11602d2702fae8b6ecb337f8b0e395079c4bb17f1b847bca65fc06706d9d8b71` ([official runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b12857)).

Model SHA256: `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`; exact revision `9217f5db79a29953eb74d5343926648285ec7e67` ([official model](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)). A missing OpenMP library was unpacked only beside the runtime from Debian's hash-verified libgomp1 package; no system package was installed.

The server binds only `127.0.0.1:8792`, uses two inference/batch threads, one request slot, 2048-token context, lower scheduling priority and a 4 GiB process address-space ceiling. Native worker threads and HTTP overhead can make total process thread count greater than two.

Read the newest final handoff for GUI, outage/reconnection, packaged-release and hosted CI results. They must not be inferred from the first successful adapter request. Safari's separate source repair is preserved at `cb6006b` with 67 in-memory checks; its final live acceptance remains pending.

The real API roundtrip subsequently passed ten checks: JARVIS answer → simulated outage only in the test client → actual Mac Qwen3.5 9B fallback → real JARVIS answer after reconnection → database close/reopen with attribution intact. The server turns took 1.387/1.397 seconds with first text at 1.185/1.220 seconds and reported 39.12/38.75 tokens/s. Mac fallback took 21.689 seconds, including an 18.340-second model load, and reported 8.75 tokens/s. These are different-size models and warm/cold states, so they are not a hardware ranking. The small server model is accepted for chat; native coding tasks require a Mac coding provider.

Reproduce the API scenario with `scripts/jarvis_acceptance.py`, supplying the approved private address, private token-file path, exact server model and a **new** output directory. `--daily` selects the packaged backend. The script never opens an owner database. Its default outage injection is simulated. `--startup` instead launches the production backend twice. Only an explicitly supplied, reviewed `--temporary-runtime-control` script can stop/start the approved nonroot temporary model; it never stops family services.

## Installed desktop acceptance

The earlier separate app was installed at `~/Applications/Personal Codex JARVIS.app`; use the latest owner handoff for the final combined Daily path. The previous Personal Codex Daily and approved Automation Preview were preserved. The primary owner database was not edited during this installation; a fresh consistent backup and a separate owner-only saved connection file were created outside Git.

Actual GUI checks passed on the owner's Mac using a disposable profile: connect saved JARVIS, discover/select its real model, observe the responding state and streamed answer, display `JARVIS` attribution and inference measurements, quit cleanly, reopen the saved conversation, reconnect without entering a credential, and ask a context-dependent follow-up. The answers were **56 → 112**. The first GUI call took 0.65 seconds, first text 0.44 seconds, with a reported 39.23 tokens/s. The installed follow-up took about 0.7 seconds.

This caught and repaired a real packaged-launch failure: the Python launcher discarded `SSH_AUTH_SOCK` after the native launcher passed it through. The private workstation now preserves that existing agent metadata; coding subprocesses still use their separate clean environment. No key was unlocked, agent started or macOS permission changed by this repair.

The working installation checkpoint `0c21e3d` passed all hosted backend/frontend/native CI jobs. Subsequent reconnect fixes clear stale connection errors, refresh the selected model catalogue, and honor the saved-connect fallback checkbox; consult the latest integration commit and its CI for that final update.

## Automatic startup and real outage acceptance

The production backend passed 14 checks against the real server: authenticated automatic discovery, actual JARVIS answer, clean application restart, actual stop of only our temporary model, app startup while that model was offline, real Mac 9B fallback, automatic discovery after the model was restarted, and another real JARVIS answer. The Mac backend was ready in 0.219/0.216 seconds. The second server-ready measurement was 30.892 seconds including the outage, Mac inference and the background retry interval. No manual Connect request was used.

This exposed and fixed an offline-start defect: fallback consent now comes from the validated private saved configuration even before a live server session exists. Authentication/TLS failures revoke fallback approval; explicit Disconnect still clears it. Regression tests cover those distinctions. A temporary test helper initially failed its port check; the owned model was restored, the helper was corrected, and the complete live scenario passed.

A process restart is **not a server reboot**. Protected persistent storage, system-service startup and reboot recovery remain unverified because administrator authentication is unavailable. Never place the model in a world-writable shared parent to conceal this limitation.

The private-hybrid packaged workstation also passed 27 live study checks (PDF/PPTX/DOCX/TXT/Markdown, grounded replies, quiz, cancellation, regeneration, isolation and recovery) and repaired a disposable calculator project with real Mac inference and independently passing tests in 30.87 seconds. These are bounded acceptance scenarios, not universal task completion.
