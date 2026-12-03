"""Display-only build identity. Git is optional and never needed when frozen."""
import json
from pathlib import Path
import subprocess
import sys


def source_identity(root: Path) -> dict:
    import tomllib
    version = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf8'))['project']['version']
    commit, dirty = 'unknown', None
    try:
        options = dict(cwd=root, capture_output=True, text=True, timeout=3,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        revision = subprocess.run(['git', 'rev-parse', '--short=12', 'HEAD'], **options)
        if revision.returncode == 0:
            commit = revision.stdout.strip()
            state = subprocess.run(['git', 'status', '--porcelain'], **options)
            dirty = bool(state.stdout.strip()) if state.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return dict(application='Modern DATCOM', version=version, git_commit=commit,
                git_dirty=dirty, build_date_utc=None, kind='source checkout')


def load_build_info(root: Path) -> dict:
    if getattr(sys, 'frozen', False):
        try:
            return json.loads((root / 'build_info.json').read_text(encoding='utf8'))
        except (OSError, ValueError):
            return dict(version='unknown', git_commit='unknown', git_dirty=None,
                        build_date_utc=None, kind='unidentified distribution')
    return source_identity(root)


def display_identity(info: dict) -> str:
    commit = info['git_commit'] + (' + working tree changes' if info.get('git_dirty') else '')
    return f"Modern DATCOM {info['version']} | {info.get('kind', 'Windows build')} | Build: {info.get('build_date_utc') or 'not built (source)'} | Git: {commit}"
