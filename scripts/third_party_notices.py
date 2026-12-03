#!/usr/bin/env python3
"""Preserve bundled JS/Mac Rust notices; never assign a license to Personal Codex."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]


def generate(metadata,output):
    notices={};entries=[];missing=[];fetched={}
    def add(name,version,license_id,source,files):
        ids=[]
        for label,raw in files:
            key=hashlib.sha256(raw).hexdigest()[:16]
            notices.setdefault(key,(label,raw.decode('utf-8',errors='replace')));ids.append(key)
        entries.append(f'{name} {version} | {license_id}\nSource: {source}\nNotices: '+(', '.join(ids) or 'see corresponding source and SPDX terms')+'\n')
        if not files:missing.append(name)
    def local(folder):
        return [(p.name,p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file() and not p.is_symlink()
                and p.name.lower().startswith(('license','licence','copying','copyright','notice','ofl'))]
    lock=json.loads((ROOT/'desktop/package-lock.json').read_text())
    for location,record in sorted(lock['packages'].items()):
        if not location.startswith('node_modules/') or record.get('dev'):continue
        folder=ROOT/'desktop'/location
        if not folder.is_dir():raise ValueError('Install the locked npm packages first')
        info=json.loads((folder/'package.json').read_text());files=local(folder)
        if info['name'] in {'remark-math','rehype-katex'}:
            prefix='d5d0660b' if info['name']=='remark-math' else '88a9497e'
            p=next((ROOT/'third_party').glob(f'remark-math-{prefix}-notice.txt'));files.append((p.name,p.read_bytes()))
        add(info['name'],info['version'],info.get('license','not specified'),f'https://www.npmjs.com/package/{info["name"]}/v/{info["version"]}',files)
    data=json.loads(metadata.read_text());nodes={n['id']:n for n in data['resolve']['nodes']};seen=set();stack=[data['resolve']['root']]
    while stack:
        key=stack.pop()
        if key in seen:continue
        seen.add(key);stack.extend(nodes[key]['dependencies'])
    for pkg in sorted(data['packages'],key=lambda p:(p['name'],p['version'])):
        if pkg['id'] not in seen or not pkg.get('source'):continue
        folder=Path(pkg['manifest_path']).parent;files=local(folder)
        if not files:
            vcs=folder/'.cargo_vcs_info.json';sha=json.loads(vcs.read_text()).get('git',{}).get('sha1','') if vcs.is_file() else ''
            repo=urlsplit(pkg.get('repository') or '');parts=repo.path.strip('/').removesuffix('.git').split('/')
            if repo.hostname=='github.com' and len(parts)==2 and re.fullmatch('[a-f0-9]{40}',sha):
                key=(repo.path,sha)
                if key not in fetched:
                    fetched[key]=[]
                    for filename in ['LICENSE.md','LICENSE.txt','LICENSE','LICENCE','LICENSE-MIT']:
                        url=f'https://raw.githubusercontent.com/{parts[0]}/{parts[1]}/{sha}/{filename}'
                        try:
                            with urlopen(url,timeout=10) as response:raw=response.read(100_001)
                            if len(raw)>100_000:continue
                            fetched[key]=[(url,raw)];break
                        except OSError:continue
                files=fetched[key]
        if not files and pkg.get('license')=='MPL-2.0':
            for other in data['packages']:
                if other.get('license')=='MPL-2.0':
                    shared=local(Path(other['manifest_path']).parent)
                    if shared:
                        files=shared;break
        add(pkg['name'],pkg['version'],pkg.get('license') or 'not specified',f'https://crates.io/crates/{pkg["name"]}/{pkg["version"]}',files)
    header='''Personal Codex — third-party distribution notices

These upstream notices cover locked production JavaScript and reachable ARM64 Mac Rust dependencies. They do not assign a license to Personal Codex. Package source/version links are included. OS frameworks and separately downloaded model weights are not redistributed here. Unmodified corresponding source is available at the linked package versions. Some upstream archives publish SPDX terms/source references without a separate notice file; those entries are identified below. This inventory is not a substitute for legal review.

'''
    output.write_text(header+'\n'.join(entries)+'\nUPSTREAM NOTICE TEXTS\n'+''.join('\n'+'='*72+f'\nNotice {key}\nOrigin: {origin}\n\n{text}\n' for key,(origin,text) in sorted(notices.items())))
    print(json.dumps({'packages':len(entries),'unique_notice_texts':len(notices),'source_reference_only':missing,'project_license_added':False}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cargo-metadata',type=Path,required=True);parser.add_argument('--output',type=Path,default=ROOT/'THIRD_PARTY_NOTICES.txt');args=parser.parse_args();generate(args.cargo_metadata,args.output)
