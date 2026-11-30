#!/usr/bin/env python3
"""Owner-approved, one-time privileged install of ONLY Personal Codex inference.

This file is a reviewed deployment operation, never called by the Mac application.
Uses existing downloaded bytes; no packages, accounts, Docker or network changes.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import resource
import shutil
import signal
import socket
import stat
import subprocess
import tarfile
import time
import urllib.request

SOURCE=Path('/var/tmp/Personal-Codex')
DEST=Path('/DATA/PersonalCodex')
UNIT=Path('/etc/systemd/system/personal-codex-inference.service')
HASHES={'runtime.tar.gz':'11602d2702fae8b6ecb337f8b0e395079c4bb17f1b847bca65fc06706d9d8b71',
        'qwen2.5-0.5b-instruct-q4_k_m.gguf':'74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db',
        'llama-b12857/libgomp.so.1':'f9a9ad78a8dc39c0e90a265ffa551fae6c92a40f360889b44a7e141f9a2adfb1'}


def read_regular(path, maximum):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>maximum:raise ValueError('Expected bounded regular deployment input')
        return stream.read(maximum+1)


def copy_verified(source,destination,digest,maximum):
    data=read_regular(source,maximum)
    if len(data)>maximum or hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError('Deployment input checksum mismatch')
    fd=os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o444)
    with os.fdopen(fd,'wb') as target:target.write(data);target.flush();os.fsync(target.fileno())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-reviewed-unit',type=Path,required=True)
    parser.add_argument('--unit-sha256',required=True)
    args=parser.parse_args()
    if os.geteuid()!=0:raise SystemExit('This exact one-time install requires separately approved administration')
    user=pwd.getpwnam('samarthramesha')
    if (user.pw_uid,user.pw_gid)!=(999,1000):raise ValueError('Owner identity changed; review again')
    parent=DEST.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=0 or parent.st_mode&0o022:
        raise ValueError('Persistent parent is not protected')
    if os.path.lexists(DEST) or os.path.lexists(UNIT):raise ValueError('Refusing to replace any existing path or service')
    unit=read_regular(args.apply_reviewed_unit,16_000)
    if hashlib.sha256(unit).hexdigest()!=args.unit_sha256:raise ValueError('Reviewed unit hash mismatch')
    if SOURCE.is_symlink() or (SOURCE/'llama-b12857').is_symlink() or SOURCE.stat().st_uid!=999 or SOURCE.stat().st_mode&0o077:
        raise ValueError('Temporary source is not owner-private')
    token=read_regular(SOURCE/'inference-token',1024).strip()
    if not 32<=len(token)<=512 or not token.isascii() or any(chr(c).isspace() for c in token):
        raise ValueError('Invalid inference credential')
    previous=json.loads(read_regular(SOURCE/'deployment.json',4000))
    pid=previous['pid'];process=Path('/proc')/str(pid)
    if process.exists() and (process.stat().st_uid!=999 or (process/'exe').resolve()!=SOURCE/'llama-b12857/llama-server'):
        raise ValueError('Temporary process identity changed; refusing to stop it')
    os.umask(0o077);DEST.mkdir(mode=0o755);DEST.chmod(0o755)
    try:
        copy_verified(SOURCE/'runtime.tar.gz',DEST/'runtime.tar.gz',HASHES['runtime.tar.gz'],30_000_000)
        with tarfile.open(DEST/'runtime.tar.gz') as archive:archive.extractall(DEST,filter='data')
        (DEST/'llama-b12857').rename(DEST/'runtime')
        copy_verified(SOURCE/'llama-b12857/libgomp.so.1',DEST/'runtime/libgomp.so.1',HASHES['llama-b12857/libgomp.so.1'],2_000_000)
        for path in (DEST/'runtime').rglob('*'):
            if not path.is_symlink():path.chmod(0o755 if path.is_dir() or path.stat().st_mode&0o111 else 0o444)
        (DEST/'models').mkdir(mode=0o755);(DEST/'models').chmod(0o755)
        name='qwen2.5-0.5b-instruct-q4_k_m.gguf'
        copy_verified(SOURCE/name,DEST/'models'/name,HASHES[name],491_400_032)
        secrets=DEST/'secrets';secrets.mkdir(mode=0o710);os.chown(secrets,0,1000);secrets.chmod(0o710)
        secret=secrets/'inference-token';secret.write_bytes(token+b'\n');os.chown(secret,999,1000);secret.chmod(0o400)
        saved=DEST/'personal-codex-inference.service';saved.write_bytes(unit);saved.chmod(0o644)
        subprocess.run(['systemd-analyze','verify',str(saved)],check=True)
        with UNIT.open('xb') as output:output.write(unit)
        UNIT.chmod(0o644)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        if process.exists():
            os.kill(pid,signal.SIGTERM)
            for _ in range(100):
                with socket.socket() as probe:
                    if probe.connect_ex(('127.0.0.1',8792))!=0:break
                time.sleep(.1)
            else:raise ValueError('Owned temporary listener did not stop')
        subprocess.run(['systemctl','enable','--now',UNIT.name],check=True)
        for _ in range(120):
            try:
                req=urllib.request.Request('http://127.0.0.1:8792/v1/models',headers={'Authorization':'Bearer '+token.decode()})
                with urllib.request.urlopen(req,timeout=1) as reply:catalog=json.load(reply)
                if any(row.get('id')=='qwen2.5-0.5b-jarvis' for row in catalog.get('data',[])):break
            except (OSError,ValueError):pass
            time.sleep(.25)
        else:raise ValueError('Persistent service health check failed')
        print(json.dumps({'service':UNIT.name,'durable_root':str(DEST),'enabled':True,'authenticated_models_verified':True,'reboot_performed':False}))
    except Exception:
        # Leave all copied bytes/receipts for inspection; never erase owner data.
        if UNIT.exists():subprocess.run(['systemctl','disable','--now',UNIT.name],check=False)
        print('Installation failed; only the dedicated Personal Codex service was stopped. Original runtime/model bytes are preserved.')
        raise


if __name__=='__main__':main()
