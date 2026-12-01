#!/usr/bin/env python3
"""Print the reviewable ONE-container ZimaOS application; never deploy it.

No credentials are embedded. The existing private bootstrap supplies the already
verified model and dedicated token. Apply only after explicit scoped approval.
"""
import argparse
import json
import re

IMAGE = 'ghcr.io/ggml-org/llama.cpp@sha256:694da43857633623f1748a72180b453c2db56e4f423eacc5b5584215258c2376'
IMAGE_REVISION = '713fee7fb05ceb2d5850dece2233019254da2055'
MODEL = 'qwen2.5-0.5b-instruct-q4_k_m.gguf'
MODEL_SHA = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
MODEL_BYTES = 491400032
NAME = 'personal-codex-inference'
PRIVATE_GID = 63123


def bootstrap_script(model_sha=MODEL_SHA, model_bytes=MODEL_BYTES):
    """Test fixtures may substitute a tiny model; the CLI always uses reviewed constants."""
    if not re.fullmatch('[a-f0-9]{64}', model_sha) or not isinstance(model_bytes, int) or model_bytes <= 0:
        raise ValueError('Invalid expected model identity')
    return f'''set -eu
umask 077
export LC_ALL=C OMP_NUM_THREADS=2
ulimit -c 0
ulimit -n 128
ulimit -v 4194304
fail() {{ echo "Personal Codex bootstrap refused: $1" >&2; exit 70; }}
model={MODEL}
expected={model_sha}
test -d /data && test ! -L /data || fail data_directory
test "$(stat -c %u /data)" = 0 || fail data_owner
if test ! -e /data/.ready; then
    test -z "$(ls -A /data)" || fail nonempty_uninitialized_data
    test -f /bootstrap/$model && test ! -L /bootstrap/$model || fail bootstrap_model
    test "$(stat -c %s /bootstrap/$model)" = {model_bytes} || fail model_size
    printf '%s  %s\n' "$expected" "/bootstrap/$model" | sha256sum --status -c - || fail source_checksum
    test -f /bootstrap/inference-token && test ! -L /bootstrap/inference-token || fail bootstrap_token
    test "$(wc -l < /bootstrap/inference-token)" -eq 1 || fail token_lines
    grep -Eq '^[A-Za-z0-9_-]{{32,512}}$' /bootstrap/inference-token || fail token_format
    chown 0:{PRIVATE_GID} /data
    chmod 0750 /data
    mkdir /data/models /data/secrets
    chown 0:{PRIVATE_GID} /data/models /data/secrets
    chmod 0550 /data/models
    chmod 0510 /data/secrets
    cp --reflink=never /bootstrap/$model /data/models/.model.partial
    printf '%s  %s\n' "$expected" /data/models/.model.partial | sha256sum --status -c - || fail copied_checksum
    chown 0:{PRIVATE_GID} /data/models/.model.partial
    chmod 0440 /data/models/.model.partial
    mv /data/models/.model.partial /data/models/$model
    cp /bootstrap/inference-token /data/secrets/.token.partial
    chown 0:{PRIVATE_GID} /data/secrets/.token.partial
    chmod 0440 /data/secrets/.token.partial
    mv /data/secrets/.token.partial /data/secrets/inference-token
    printf '%s\n' "$expected" > /data/.ready.partial
    chmod 0444 /data/.ready.partial
    mv /data/.ready.partial /data/.ready
    sync -f /data/.ready
fi
test ! -L /data/.ready && test "$(stat -c %u:%a /data/.ready)" = 0:444 || fail marker_identity
test "$(cat /data/.ready)" = "$expected" || fail marker_checksum
test "$(stat -c %u:%g:%a /data)" = 0:{PRIVATE_GID}:750 || fail data_permissions
test "$(stat -c %u:%g:%a /data/models)" = 0:{PRIVATE_GID}:550 || fail model_directory_permissions
test "$(stat -c %u:%g:%a /data/secrets)" = 0:{PRIVATE_GID}:510 || fail secret_directory_permissions
test ! -L /data/models/$model && test "$(stat -c %u:%g:%a /data/models/$model)" = 0:{PRIVATE_GID}:440 || fail model_permissions
printf '%s  %s\n' "$expected" "/data/models/$model" | sha256sum --status -c - || fail persistent_checksum
test ! -L /data/secrets/inference-token && test "$(stat -c %u:%g:%a /data/secrets/inference-token)" = 0:{PRIVATE_GID}:440 || fail token_permissions
grep -Eq '^[A-Za-z0-9_-]{{32,512}}$' /data/secrets/inference-token || fail persistent_token_format
# Only initialization uses container root. The server loses all capabilities when
# switching to UID999 and a private numeric GID; no host account/group is changed.
exec chroot --userspec=999:{PRIVATE_GID} --groups={PRIVATE_GID} / /usr/bin/nice -n 10 /app/llama-server \\
  -m /data/models/$model --api-key-file /data/secrets/inference-token \\
  --host 0.0.0.0 --port 8792 --alias qwen2.5-0.5b-jarvis \\
  --threads 2 --threads-batch 2 --threads-http 2 --ctx-size 2048 \\
  --parallel 1 --n-predict 384 -ngl 0 --no-webui --no-slots --log-verbosity 1
'''


def manifest(persistent=False):
    script = bootstrap_script().replace('$', '$$')  # Compose expands $$ to literal shell $.
    result = {
        'name': NAME,
        'services': {NAME: {
            'image': IMAGE, 'platform': 'linux/amd64', 'container_name': NAME,
            'entrypoint': ['/bin/sh', '-ec', script], 'command': [],
            'environment': {'OMP_NUM_THREADS': '2', 'LLAMA_ARG_HOST': '0.0.0.0', 'LLAMA_ARG_PORT': '8792'},
            'ports': [{'host_ip': '127.0.0.1', 'published': '8792', 'target': 8792, 'protocol': 'tcp'}],
            'networks': ['inference_private'],
            'volumes': [
                {'type': 'bind', 'source': '/DATA/PersonalCodex', 'target': '/data'},
                {'type': 'bind', 'source': '/var/tmp/Personal-Codex', 'target': '/bootstrap', 'read_only': True},
            ],
            'read_only': True, 'tmpfs': ['/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777'],
            'privileged': False, 'cap_drop': ['ALL'],
            'cap_add': ['CHOWN', 'DAC_OVERRIDE', 'SETUID', 'SETGID', 'SYS_CHROOT'],
            'security_opt': ['no-new-privileges:true'],
            'cpus': 1.0, 'cpu_shares': 10, 'mem_limit': '1536M', 'memswap_limit': '1536M', 'pids_limit': 32,
            'deploy': {'resources': {'limits': {'cpus': '1.0', 'memory': '1536M', 'pids': 32}}},
            'ulimits': {'nofile': {'soft': 128, 'hard': 128}, 'core': 0, 'as': 4294967296},
            'restart': 'unless-stopped', 'stop_grace_period': '15s',
            'healthcheck': {'test': ['CMD', 'curl', '--fail', '--silent', '--max-time', '3', 'http://127.0.0.1:8792/health'],
                            'interval': '30s', 'timeout': '5s', 'retries': 3, 'start_period': '60s'},
            'logging': {'driver': 'json-file', 'options': {'max-size': '10m', 'max-file': '2'}},
        }},
        # Docker's internal-only bridge does not publish the host loopback endpoint
        # needed by SSH forwarding. Use a separate bridge with ONLY a loopback
        # publication. Default bridge egress remains available; do not call this
        # an outbound firewall or join an existing family application's network.
        'networks': {'inference_private': {'name': NAME + '-private', 'driver': 'bridge', 'internal': False}},
        'x-casaos': {'main': NAME, 'author': 'Personal Codex', 'category': 'Utilities',
                     'title': {'en_us': 'Personal Codex private inference'}},
    }
    if persistent:
        # After the first verified copy, update ONLY this app to remove its RAM
        # source. Every runtime mount then lives on disk, including after reboot.
        result['services'][NAME]['volumes'] = [result['services'][NAME]['volumes'][0]]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--persistent', action='store_true', help='Final configuration after successful protected copy')
    args = parser.parse_args()
    print(json.dumps(manifest(persistent=args.persistent), indent=2))
