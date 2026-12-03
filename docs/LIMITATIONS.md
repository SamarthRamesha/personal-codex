# Supported scope and remaining limitations

- **Mac application:** Apple Silicon build, macOS14+ deployment target; actual owner-machine acceptance on macOS26.6/M3/16GB. Other versions and Intel desktop distribution are not certified. Python3.11+ and local Ollama/model weights are separate dependencies.
- **Model quality:** local models can produce incorrect answers, code or citations. Compare study work with source documents and independently test code. Mac Qwen3.5 9B is the study default; the much smaller JARVIS0.5B model is for light questions.
- **JARVIS:** real private SSH inference, attribution, discovery and guarded Mac fallback are implemented. The existing owner's runtime is temporary/RAM-backed. Durable storage and independent startup remain blocked by unavailable legitimate administrator authentication. No server reboot acceptance or family-service change is claimed.
- **Browser automation:** Safari is unavailable through both new-browser and generic application scopes. Other browser workflows remain experimental, scoped and reviewed. No universal browser acceptance is claimed.
- **Native automation:** selected-window actions and OCR are bounded, permission-dependent and reviewed. Changed targets, stale observations and cancellation stop execution. Passing disposable-window checks does not certify every app or autonomous workflow.
- **Recovery/storage:** verified SQLite snapshots and separate-destination restore are available. Original files, external repositories, credentials and models need separate backups. Encrypted recovery has a64MiB envelope cap; no automatic off-device/full-machine recovery or hard whole-volume quota is claimed.
- **Distribution:** locally ad-hoc signed, not Developer-ID notarized. Keep OS security protections enabled. There is no trusted automatic-update system.
- **Dependency maintenance:** current security advisories and residual platform/upstream maintenance warnings are recorded in the QA report; a clean npm audit is not a guarantee of complete software security.

See [the owner guide](OWNER_HANDOFF.md) and release notes for exact source, installed acceptance, checksums and rollback. Historical reports do not supersede this scope.
