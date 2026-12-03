"""Build and pin unchanged Original DATCOM and its app-local MinGW runtimes."""
from pathlib import Path
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import shutil
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from modern_datcom.native_backend import SOURCE_SHA256
from modern_datcom.validation.oracle import compile_oracle


def build_engine(compiler: str, destination: Path) -> dict:
    destination=destination.resolve()
    if destination.exists(): raise ValueError('Engine destination already exists; choose a fresh directory')
    source=ROOT/'references/digital_datcom/datcom.f'
    if sha256(source.read_bytes()).hexdigest()!=SOURCE_SHA256: raise ValueError('Original source hash mismatch')
    compiler_path=Path(shutil.which(compiler) or compiler).resolve(strict=True)
    evidence=ROOT/'build'/('native-engine-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    exe=compile_oracle(source,evidence,compiler=str(compiler_path))
    destination.mkdir(parents=True)
    shutil.copy2(exe,destination/'datcom.exe')
    objdump=compiler_path.parent/'objdump.exe'
    queue=[exe]; found={}
    while queue:
        binary=queue.pop()
        imports=subprocess.run([str(objdump),'-p',str(binary)],capture_output=True,text=True,timeout=20,check=True).stdout
        for name in re.findall(r'DLL Name:\s*(\S+)',imports):
            path=compiler_path.parent/name
            if not path.is_file() or name in found: continue  # Windows system DLLs stay system-provided.
            found[name]=sha256(path.read_bytes()).hexdigest();queue.append(path)
            shutil.copy2(path,destination/name)
    build=json.loads((evidence/'build.json').read_text(encoding='utf8'))
    info=dict(schema='original-datcom-engine/1',backend='original-digital-datcom',
        label='Original Digital DATCOM — unchanged-source gfortran baseline',
        source_sha256=SOURCE_SHA256, executable_sha256=sha256((destination/'datcom.exe').read_bytes()).hexdigest(),
        runtime_files=found,compiler_version=build['compiler_version'],
        command=[compiler_path.name, *build['command'][1:-3], source.relative_to(ROOT).as_posix(),
                 '-o', exe.relative_to(ROOT).as_posix()],
        build_date_utc=datetime.now(timezone.utc).isoformat(),evidence=evidence.relative_to(ROOT).as_posix(),
        source_modified=False,baseline_flags=['-std=legacy'])
    (destination/'manifest.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf8')
    shutil.copy2(ROOT/'references/digital_datcom/readme.txt',destination/'ORIGINAL_README.txt')
    # Preserve the runtime redistribution terms from the compiler installation.
    notices=destination/'RUNTIME_NOTICES.txt'
    candidates=[compiler_path.parent.parent/'share/licenses/libgfortran/COPYING.RUNTIME',
                compiler_path.parent.parent/'share/licenses/libgfortran/COPYING3',
                compiler_path.parent.parent/'share/licenses/libgcc/COPYING.RUNTIME',
                compiler_path.parent.parent/'share/licenses/libgcc/COPYING3',
                compiler_path.parent.parent/'share/licenses/libquadmath/COPYING.LIB',
                compiler_path.parent.parent/'share/licenses/libwinpthread/COPYING']
    text=['MinGW-w64 GCC runtimes; GCC Runtime Library Exception applies to libgcc/libgfortran.\n']
    for path in candidates:
        if path.is_file(): text.extend([str(path.name)+'\n',path.read_text(encoding='utf8',errors='replace')])
    notices.write_text('\n'.join(text),encoding='utf8')
    return info


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler',default='gfortran')
    parser.add_argument('--out',type=Path,default=ROOT/'data/native_backend/runtime')
    args=parser.parse_args()
    result=build_engine(args.compiler,args.out)
    print(json.dumps(result,indent=2))
