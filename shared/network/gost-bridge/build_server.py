#!/usr/bin/env python3
"""Build the pinned Linux production bridge and local certificate issuer."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import build as core


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archives',type=Path,required=True);p.add_argument('--work',type=Path,required=True)
    p.add_argument('--cmake',default='cmake');p.add_argument('--cc',default='cc');p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--resume',action='store_true');args=p.parse_args()
    if platform.system()!='Linux' or platform.machine() not in ('x86_64','amd64'):
        p.error('The production package requires Linux amd64; use the pinned build container')
    if not 1<=args.jobs<=16:p.error('Use 1..16 build jobs')
    args.target='linux';args.ndk=None;core.build(args)
    source=Path(__file__).resolve().parent;work=args.work.resolve()
    subprocess.run([args.cc,'-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(work/'prefix/include'),
        str(source/'certificate.c'),str(work/'libTeaGOST.a'),'-lpthread','-ldl','-o',str(work/'tea-gost-cert')],check=True)
    sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
    metadata=json.loads((work/'build.json').read_text())
    metadata['executables_sha256']={name:sha(work/name) for name in ('tea-gost','tea-gost-cert')}
    metadata['certificate_source_sha256']=sha(source/'certificate.c')
    metadata['certificate_builder_sha256']=sha(source/'build_server.py')
    (work/'build.json').write_text(json.dumps(metadata,indent=2)+'\n')


if __name__=='__main__':main()
