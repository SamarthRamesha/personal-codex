# Dedicated ZimaOS inference app — approved scope, conversion verification blocked

This is a **reviewed configuration, not an installed service**. The owner approved its documented isolation, limits and rollback after residual shared-server risk was disclosed, with family files/services required to remain untouched. No zero-risk guarantee was made. The accepted Mac application and working temporary JARVIS process are unchanged. The already approved system-service alternative still requires legitimate administrator authentication.

The supported alternative uses the owner's existing signed-in ZimaOS **App Store → Add a containerized application → Import** interface. It does not grant Docker access to the ordinary SSH account, change passwords, use sudo, or bypass the dashboard's authorization. Only one application/container is defined, matching the current importer's one-container notice.

## Reviewed inputs and two configurations

`python3 scripts/jarvis_zimaos_app.py` prints the initial copy configuration. After that copy and a real authenticated inference check succeed, `python3 scripts/jarvis_zimaos_app.py --persistent` prints the final configuration for **the same application**. The only mount removed is its temporary `/bootstrap` source. The final application mounts only its protected disk directory; no RAM-backed source is needed after a reboot.

- Official CPU runtime: `ghcr.io/ggml-org/llama.cpp@sha256:694da43857633623f1748a72180b453c2db56e4f423eacc5b5584215258c2376`, linux/amd64, version b12888, upstream revision `713fee7fb05ceb2d5850dece2233019254da2055`. The image was found through the official public registry and pinned by digest; approximately 296 MB compressed. No floating tag is used for installation.
- Existing model only: Qwen2.5 0.5B Q4_K_M, 491,400,032 bytes; SHA256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. No new large model is downloaded.
- Reuse the existing dedicated inference token without printing it or placing it in the manifest, Git, image, logs or acceptance report.
- New dedicated destination: `/DATA/PersonalCodex`, confirmed absent before preparation, under a root-owned protected parent on durable ext4. Root owns the model/token and directories. The runtime can read them but cannot overwrite, chmod or replace them.
- Root is used only for initialization **inside this container**, with five explicit capabilities: CHOWN, DAC_OVERRIDE, SETUID, SETGID, SYS_CHROOT. The inference process then runs as UID999/GID63123 with zero effective capabilities and no-new-privileges. The numeric private GID was unused; no host account, group or permission membership is added.

## Network, storage and resource boundaries

Only host `127.0.0.1:8792` is published. The container's `0.0.0.0:8792` listener is behind that loopback-only mapping on a **new dedicated bridge**, joined by no family container. There is no host networking, public/LAN mapping, Docker-socket mount, host PID namespace, device grant or family-directory mount. The existing strictly verified, authenticated SSH forwarding continues to reach the host loopback endpoint. JARVIS reports Docker28.3.2; Docker's older localhost-publication defect was fixed in28.0.

This is a normal dedicated bridge, **not an outbound firewall**: normal outbound connections remain possible. The initial internal-only bridge was rejected by a real CI test because it did not publish the host endpoint needed by SSH. No existing live protection was changed; that draft was never deployed. The final proposal must not be described as blocking all outbound traffic or all existing host services.

Limits: one CPU quota, two inference/batch threads, 1536 MiB memory, no swap, 32 processes/tasks, 128 descriptors, no core dumps, 4 GiB address-space ceiling, nice10, one request slot and 2048 context. The image root filesystem is read-only; `/tmp` is a bounded64 MiB noexec/nosuid/nodev tmpfs. Container logs are capped at two10 MB files. Health probes use the container's loopback endpoint. Restart policy is `unless-stopped`.

## Evidence and apply gate

The real pinned image passed all eleven [final synthetic container checks](https://github.com/SamarthRamesha/personal-codex/actions/runs/46622108094): privilege drop, protected data, loopback publication, CPU/memory/task limits, dedicated network, restart policy, recreated container with **no bootstrap mount**, and unknown-existing-data refusal. The fixture uses tiny synthetic files and a test HTTP executable. **It is not a real-model or ZimaOS deployment pass.** The matching integration source d4b1bfb also passed [all release CI jobs](https://github.com/SamarthRamesha/personal-codex/actions/runs/46622107714).

On **2 December**, both approved manifest hashes matched. The supported importer converted the draft, showing the digest, loopback port, dedicated paths, memory limit, nonprivileged checkbox, capability additions and restart policy. **The deployment gate did not pass:** Network was blank, and its dropdown offered `personal-codex-inference` rather than the approved `personal-codex-inference-private`. The form did not expose complete verification of capability drops, no-new-privileges, read-only root/mounts, tmpfs flags, CPU quota, swap/PID/ulimit/logging limits or entrypoint. This does not prove every unexposed field was discarded; it means the complete converted configuration could not be verified before installation.

Following the owner's explicit instruction, installation **stopped before Install**. The draft was closed; the temporary model was never stopped and no server configuration was changed. Reopening the import box alone is not the remaining dependency. A supported method must preserve and expose the complete configuration for verification, or an authorized administrator must authenticate the already reviewed system-service route. Do not deploy first and hope that post-install checks establish protections that were required beforehand.

The owner's approval still covers both exact reviewed configurations and their scoped transition/rollback. It does not authorize a weakened substitute, an existing family network, host networking, broader mounts or privilege/authentication workarounds. Keep the functioning temporary runtime and accepted Mac fallback intact while this gate is blocked.

After approval, verify real authenticated inference and refusal of an invalid credential, host loopback-only reachability, zero effective model capabilities/nonroot identity, actual cgroup/resource limits, protected file ownership, final removal of the bootstrap mount, dedicated restart policy, process stop/start, automatic Mac reconnection and consented Mac fallback. Use the app's own settings/export/terminal only for this dedicated application if the ordinary account cannot read its protected metadata. Do not read the token itself in a terminal or report.

Autostart configuration and a disk-only app restart can be verified without rebooting family services. A whole-server reboot requires separate permission and must remain **NOT TESTED** until performed.

## Rollback

Stop only the new Personal Codex inference app through its authorized dashboard control. Confirm port8792 is free. Run the preserved temporary-runtime control helper's `start` operation through the existing strict SSH identity; it validates the original model/library hashes, refuses an occupied port and starts only the previous owned runtime with its established limits. Verify real inference and app reconnection. Keep the new protected disk data and previous files for review; do not delete or overwrite them, remove family networks, change Docker configuration or restart the daemon.

If root authentication becomes available instead, choose the already reviewed system-service installer only after reconciling this proposal's destination: that installer refuses an existing `/DATA/PersonalCodex` rather than overwriting it. Do not run both installation paths against the same directory.

## Endgame route check — 2 December

A fresh read-only check found ZimaOS1.6.2, ordinary UID999, a root-owned `/DATA` home that this account cannot write, no user service bus and no lingering user manager. The dedicated disk destination is still absent. The owner requested that administrator availability be checked directly; a single noninteractive privilege listing returned `sudo: a password is required`. No privileged action or credential change ran.

The vendor documents native YAML editing as a ZimaOS1.7 addition ([official release announcement](https://community.zimaspace.com/t/zimaos-v1-7-0-release-the-nas-rabbit-hole-starts-here/9062)). This is a newer platform feature, not an already available control on the inspected1.6.2 system. A whole-server upgrade is outside the dedicated-app approval and may affect family services. The unchanged legacy importer was not retried. No supported same-isolation deployment route has been established with this account's current storage/startup permissions. The legitimate remaining route is administrator authentication for the existing hash-reviewed installer; do not substitute login-shell startup, an unrestricted daemon or hidden APIs. Mac release work continues independently.
