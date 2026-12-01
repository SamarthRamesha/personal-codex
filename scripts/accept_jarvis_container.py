#!/usr/bin/env python3
"""CI-only Docker acceptance of the reviewed bootstrap with tiny SYNTHETIC files.

No SSH, JARVIS, real model/token or owner directory is used. Creates only unique
CI containers/network/scratch paths. Does not certify real inference or ZimaOS.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import uuid

from jarvis_zimaos_app import IMAGE, MODEL, PRIVATE_GID, bootstrap_script, manifest

FIXTURE = r'''
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <netinet/in.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void) {
  if (getuid()!=999 || getgid()!=63123) return 61;
  FILE *f=fopen("/proc/self/status","r"); if(!f) return 62;
  char line[512]; unsigned long caps=1; int nnp=0;
  while(fgets(line,sizeof line,f)) {
    if(!strncmp(line,"CapEff:",7)) caps=strtoul(line+7,NULL,16);
    if(!strncmp(line,"NoNewPrivs:",11)) nnp=atoi(line+11);
  } fclose(f);
  if(caps || nnp!=1 || access("/data",W_OK)==0 ||
     chmod("/data/secrets/inference-token",0600)==0 ||
     access("/var/run/docker.sock",F_OK)==0) return 63;
  f=fopen("/etc/personal-codex-should-refuse","w"); if(f) return 64;
  printf("synthetic uid999 gid63123 capabilities0 no-new-privileges1 protected-data1\n"); fflush(stdout);
  int s=socket(AF_INET,SOCK_STREAM,0), one=1;
  if(s<0 || setsockopt(s,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one)) return 65;
  struct sockaddr_in a={0}; a.sin_family=AF_INET; a.sin_port=htons(8792); a.sin_addr.s_addr=htonl(INADDR_ANY);
  if(bind(s,(void*)&a,sizeof a) || listen(s,8)) return 65;
  for(;;) {int c=accept(s,NULL,NULL); if(c<0) continue; char b[4096];
    ssize_t received=read(c,b,sizeof b); if(received<=0) {close(c); continue;}
    const char *r="HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\n{\"ok\":true}";
    ssize_t written=write(c,r,strlen(r)); if(written<0) {close(c); continue;} close(c);}
}
'''


def command(*args):
    try:
        return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=180).stdout
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f'{args[0]} failed ({error.returncode}): {error.stderr[-2400:]}') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ci-docker', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit('Refusing to overwrite evidence')
    scratch = Path(tempfile.mkdtemp(prefix='personal-codex-container-ci-'))
    unique = 'pc-bootstrap-ci-' + uuid.uuid4().hex[:12]
    data = scratch / 'persist'  # Docker creates this as root, as on ZimaOS.
    source = scratch / 'bootstrap'; source.mkdir(mode=0o755)
    source.chmod(0o755)
    model = b'PERSONAL-CODEX-SYNTHETIC-MODEL-NOT-INFERENCE\n'
    (source / MODEL).write_bytes(model)
    (source / 'inference-token').write_text('synthetic_only_' + 'A' * 48 + '\n')
    for path in source.iterdir(): path.chmod(0o444)
    c_source = scratch / 'fixture.c'; c_source.write_text(FIXTURE)
    binary = scratch / 'fixture'
    command('cc', '-O2', '-Wall', '-Werror', str(c_source), '-o', str(binary))
    binary.chmod(0o755); scratch.chmod(0o755)
    spec = manifest(); spec['name'] = unique
    service = next(iter(spec['services'].values()))
    service['container_name'] = unique
    service['entrypoint'][2] = bootstrap_script(hashlib.sha256(model).hexdigest(), len(model)).replace('$', '$$')
    service['volumes'][0]['source'] = str(data)
    service['volumes'][1]['source'] = str(source)
    service['volumes'].append({'type': 'bind', 'source': str(binary), 'target': '/app/llama-server', 'read_only': True})
    spec['networks']['inference_private']['name'] = unique + '-private'
    compose = scratch / 'compose.json'
    compose.write_text(json.dumps(spec))
    base = ('docker', 'compose', '-p', unique, '-f', str(compose))
    checks = []
    def record(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})
        if not passed: raise AssertionError(name)
    def wait_ready():
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen('http://127.0.0.1:8792/health', timeout=1) as response:
                    if json.load(response) == {'ok': True}: return
            except Exception: pass
            time.sleep(.2)
        raise AssertionError('Synthetic container did not become ready: ' + command(*base, 'logs', '--no-color')[-1200:])
    def inspect():
        return json.loads(command('docker', 'inspect', unique))[0]
    began = time.monotonic()
    try:
        command('docker', 'pull', IMAGE)
        help_text = command('docker', 'run', '--rm', '--network', 'none', '--user', f'999:{PRIVATE_GID}',
                            '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true', IMAGE, '--help')
        record('official_runtime_required_flags', all(flag in help_text for flag in ['--api-key-file', '--threads-http', '--no-webui', '--no-slots']))
        normalized = json.loads(command(*base, 'config', '--format', 'json'))
        normalized_service = next(iter(normalized['services'].values()))
        record('compose_loopback_binding', normalized_service['ports'][0]['host_ip'] == '127.0.0.1')
        command(*base, 'up', '-d'); wait_ready()
        info = inspect(); host = info['HostConfig']
        # `compose config` can escape dollars again for round-trip serialization.
        # Check the actual container command, not that intermediate representation.
        actual_script = info['Config']['Entrypoint'][2]
        record('container_preserves_shell_dollars', '$expected' in actual_script and '$$expected' not in actual_script)
        record('actual_nonroot_zero_capabilities_and_protected_data', 'capabilities0 no-new-privileges1 protected-data1' in command(*base, 'logs', '--no-color'))
        record('read_only_and_no_privileged_mode', host['ReadonlyRootfs'] and not host['Privileged'])
        record('actual_resource_limits', host['Memory'] == 1536*1024*1024 and host['MemorySwap'] == host['Memory']
               and host['NanoCpus'] == 1000000000 and host['PidsLimit'] == 32)
        record('actual_loopback_only_publish', host['PortBindings']['8792/tcp'] == [{'HostIp': '127.0.0.1', 'HostPort': '8792'}])
        network_name = unique + '-private'
        network = json.loads(command('docker', 'network', 'inspect', network_name))[0]
        record('dedicated_bridge_with_loopback_publish', not network['Internal'] and network['Driver'] == 'bridge'
               and list(info['NetworkSettings']['Networks']) == [network_name])
        record('restart_policy', host['RestartPolicy']['Name'] == 'unless-stopped')
        command(*base, 'down', '--timeout', '5')  # No volumes or persistent files removed.
        source.rename(scratch / 'old-bootstrap')
        # Same app/data, final disk-only configuration: no RAM bootstrap mount.
        service['volumes'] = [mount for mount in service['volumes'] if mount['target'] != '/bootstrap']
        compose.write_text(json.dumps(spec))
        command(*base, 'up', '-d'); wait_ready()
        record('recreated_container_uses_disk_without_bootstrap',
               not any(mount['Destination'] == '/bootstrap' for mount in inspect()['Mounts']))
        command(*base, 'down', '--timeout', '5')
        # An unknown nonempty target must be refused, never overwritten.
        guarded = scratch / 'unknown-existing'; guarded.mkdir(mode=0o755)
        (guarded / 'keep.txt').write_text('preserve this synthetic file')
        # Root ownership is prepared only for this unique disposable CI scratch path.
        command('docker', 'run', '--rm', '--network', 'none', '--cap-drop', 'ALL', '--cap-add', 'CHOWN',
                '--mount', f'type=bind,source={guarded},target=/owned', '--entrypoint', '/bin/chown', IMAGE, '0:0', '/owned')
        rejected = copy.deepcopy(spec); rejected_service = next(iter(rejected['services'].values()))
        rejected_service['volumes'][0]['source'] = str(guarded); rejected_service['restart'] = 'no'
        compose.write_text(json.dumps(rejected))
        command(*base, 'up', '-d')
        for _ in range(50):
            if not inspect()['State']['Running']: break
            time.sleep(.1)
        record('unknown_existing_data_refused', inspect()['State']['ExitCode'] == 70
               and 'nonempty_uninitialized_data' in command(*base, 'logs', '--no-color')
               and (guarded/'keep.txt').read_text() == 'preserve this synthetic file')
        result = {'status': 'PASS', 'image': IMAGE, 'seconds': round(time.monotonic()-began, 2),
                  'checks': checks, 'scope': 'CI synthetic container/bootstrap/resource/network tests only; not real-model or ZimaOS acceptance',
                  'jarvis_accessed': False, 'real_credentials_used': False}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps(result))
    finally:
        subprocess.run((*base, 'down', '--timeout', '5'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        # Root-protected test data is intentionally left for the disposable CI VM's cleanup.


if __name__ == '__main__':
    main()
