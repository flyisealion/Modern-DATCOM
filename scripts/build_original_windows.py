"""Clean Original DATCOM GUI distribution; compiler is not required at runtime."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def build_distribution(target: Path) -> int:
    from modern_datcom.native_backend import NativeEngine
    from modern_datcom.native_aircraft_examples import AIRCRAFT_DIR, AIRCRAFT_EXAMPLES
    from modern_datcom.build_info import source_identity
    engine=NativeEngine.bundled(ROOT)
    from build_fixed_stick_observer import hook_digest, build as build_observer
    runtime = engine.executable.parent
    manifest = runtime/'fixed-stick.json'
    observer = runtime/'fixed-stick.exe'
    record = json.loads(manifest.read_text(encoding='utf8')) if manifest.is_file() else {}
    if (not observer.is_file() or record.get('executable_sha256') != sha256(observer.read_bytes()).hexdigest()
            or record.get('baseline_executable_sha256') != engine.sha256
            or record.get('hook_sha256') != hook_digest()):
        build_observer('gfortran')
    target=target.resolve()
    if (target/'ModernDATCOM').exists():raise ValueError('Distribution exists; choose a new --dist directory')
    work=ROOT/'build'/('original-gui-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    work.mkdir(parents=True)
    info=source_identity(ROOT)
    files=list((ROOT/'data/native_backend/runtime').iterdir())
    resources={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}
    info.update(kind='Original Digital DATCOM Windows distribution',
        build_date_utc=datetime.now(timezone.utc).isoformat(),backend='original-digital-datcom',
        entry_point='scripts/run_gui.py -> modern_datcom.gui.original_app:main',
        engine={**engine.to_dict(), 'executable':'data/native_backend/runtime/datcom.exe'},source_files={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest()
            for p in sorted((ROOT/'src').rglob('*.py'))})
    aircraft_files = [ROOT / AIRCRAFT_DIR / model.filename for model in AIRCRAFT_EXAMPLES]
    for file in aircraft_files:
        resources[file.relative_to(ROOT).as_posix()] = sha256(file.read_bytes()).hexdigest()
    guide_dir=ROOT/'data/gui/aircraft_input_guide'
    guide=json.loads((guide_dir/'guide.json').read_text(encoding='utf8'))
    guide_files=[guide_dir/'guide.json', *(guide_dir/page['svg'] for page in guide['pages'])]
    for file in guide_files:
        resources[file.relative_to(ROOT).as_posix()]=sha256(file.read_bytes()).hexdigest()
    atmosphere_files=[ROOT/'data/datcom_tables/atmosphere-1962.json', ROOT/'data/method_registry/atmosphere.json',
                      ROOT/'data/native_backend/input_catalog.json', ROOT/'data/method_registry/native-fixed-stick.json',
                      ROOT/'data/method_registry/booklet-a2-stick-free-cg.json',
                      ROOT/'data/method_registry/booklet-a2-landing-flare.json',
                      ROOT/'data/method_registry/level_flight_required_cl.json']
    atmosphere_files.extend(ROOT/'data/avl'/name for name in ('avl352.exe','avl3.52.tgz','GPL.txt'))
    for file in atmosphere_files:
        resources[file.relative_to(ROOT).as_posix()]=sha256(file.read_bytes()).hexdigest()
    catalog = ROOT/'src/modern_datcom/locale/en.json'
    resources['modern_datcom/locale/en.json'] = sha256(catalog.read_bytes()).hexdigest()
    info['runtime_resources']=resources
    (work/'build_info.json').write_text(json.dumps(info,indent=2,default=str)+'\n',encoding='utf8')
    command=[sys.executable,'-m','PyInstaller','--onedir','--windowed','--name','ModernDATCOM',
        '--paths',str(ROOT/'src'),'--specpath',str(work/'spec'),'--workpath',str(work/'work'),
        '--distpath',str(target),'--noupx','--clean']
    command.extend(['--add-data', f'{catalog}:modern_datcom/locale'])
    for file in guide_files:
        command.extend(['--add-data', f'{file}:data/gui/aircraft_input_guide'])
    for file in atmosphere_files:
        command.extend(['--add-data', f'{file}:{file.parent.relative_to(ROOT).as_posix()}'])
    for p in files:
        if p.is_file():command.extend(['--add-binary' if p.suffix.lower() in ('.exe','.dll') else '--add-data',
            f'{p}:data/native_backend/runtime'])
    for file in aircraft_files:
        command.extend(['--add-data', f'{file}:{AIRCRAFT_DIR.as_posix()}'])
    command.extend(['--add-data',f'{work/"build_info.json"}:.',str(ROOT/'scripts/run_gui.py')])
    (work/'command.json').write_text(json.dumps(command,indent=2),encoding='utf8')
    env=os.environ.copy();env['PYINSTALLER_CONFIG_DIR']=str(work/'cache')
    print('Fresh native distribution build: '+str(work),flush=True)
    with (work/'build.log').open('w',encoding='utf8') as log:
        proc=subprocess.run(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=False)
    if proc.returncode==0:
        import shutil
        from importlib import metadata
        notices = target / 'ModernDATCOM' / 'licenses'
        notices.mkdir()
        for filename in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
            shutil.copy2(ROOT / filename, notices / filename)
        shutil.copy2(Path(sys.base_prefix) / 'LICENSE.txt', notices / 'Python-LICENSE.txt')
        for name in ('PySide6', 'PySide6_Essentials', 'PySide6_Addons', 'shiboken6', 'PyInstaller', 'XlsxWriter'):
            distribution = metadata.distribution(name)
            directory = notices / name
            directory.mkdir()
            for entry in distribution.files or ():
                if '.dist-info/' in str(entry) and ('license' in str(entry).lower() or 'copying' in entry.name.lower()):
                    shutil.copy2(distribution.locate_file(entry), directory / entry.name)
        for notice in (ROOT/'data/native_backend/notices').glob('*.txt'):
            shutil.copy2(notice,target/'ModernDATCOM'/notice.name)
        guide=ROOT/'data/native_backend/DISTRIBUTION_README.txt'
        if guide.is_file():shutil.copy2(guide,target/'ModernDATCOM/README_ja.txt')
        print('Executable: '+str(target/'ModernDATCOM/ModernDATCOM.exe'),flush=True)
    else:print('Build failed; see '+str(work/'build.log'),flush=True)
    return proc.returncode


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist',type=Path,default=ROOT/'dist/original-backend-v1')
    args=parser.parse_args()
    if sys.platform!='win32':raise SystemExit('Windows build requires Windows')
    return build_distribution(args.dist)


if __name__=='__main__':raise SystemExit(main())
