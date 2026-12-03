# Personal Codex for everyday use

[Open the current installation, setup and recovery guide](OWNER_HANDOFF.md).

- Open `~/Applications/Personal Codex.app`.
- Choose Mac Qwen3.5 9B for study, or the smaller private JARVIS model for light chat.
- Attach a supported document, wait for extraction, and ask about a named page or slide. Check citations and equations against the original.
- Return to saved conversations in the sidebar; quit normally before opening another version.
- Create verified database snapshots in Settings. Restore into a separate destination and keep originals.
- Native controls/OCR require the exact app's manual macOS approval; Safari is disabled.

Current0.2.1/build5 has passed installed chat and packaged regression, but final native/OCR acceptance is pending. The preserved0.2.0/build4 app remains the rollback. [Exact QA results and remaining limitations](QA_0.2.1.md).

Developers can package a separate candidate after building the native app:

```sh
bash scripts/package_mac_daily.sh \
  "desktop/src-tauri/target/release/bundle/macos/Personal Codex.app" \
  "$HOME/Desktop/Personal Codex Daily.app"
```

The launcher supports explicit isolated `PERSONAL_CODEX_DAILY_DATA_DIR` and `PERSONAL_CODEX_DAILY_PORT` settings for acceptance. Do not point tests at an owner's profile. New candidates must pass their own permission-dependent checks; earlier release receipts do not transfer to changed signed bytes.
