"""Apply the ATHAR full-project stabilization patch safely.

From C:\\Users\\Admin\\Desktop\\ATHAR, after extracting patch ZIP:
  python ATHAR_finish_patch\\apply_patch.py          # PREVIEW
  python ATHAR_finish_patch\\apply_patch.py --apply  # backup and install
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true', help='create backups and install verified patch')
    ap.add_argument('--root', type=Path, default=Path.cwd(), help='ATHAR project root')
    args = ap.parse_args()
    root = args.root.resolve()
    manifest = json.loads((BASE/'manifest.json').read_text(encoding='utf-8'))
    if not (root/'src'/'phase5'/'verify.py').is_file():
        sys.exit(f'Not an ATHAR project root: {root}\nRun from C:\\Users\\Admin\\Desktop\\ATHAR')
    changed = []
    bad = []
    for rel, m in manifest.items():
        target = root / rel
        payload = BASE/'payload'/rel
        if sha(payload) != m['new_sha256']:
            bad.append(f'{rel}: patch payload checksum mismatch')
            continue
        if target.exists():
            current = sha(target)
            if current == m['new_sha256']:
                print('ALREADY INSTALLED:', rel)
                continue
            if current != m['original_sha256']:
                bad.append(f'{rel}: local content differs from uploaded ZIP. No overwrite allowed.')
                continue
        elif m['original_sha256'] is not None:
            bad.append(f'{rel}: expected existing file is missing')
            continue
        changed.append((rel, target, payload))
    if bad:
        print('PATCH ABORTED: source mismatch or damaged payload; nothing was modified.')
        for error in bad:
            print(' -', error)
        raise SystemExit(2)
    if not changed:
        print('Everything is already installed. No changes needed.')
        return
    print('Root:', root)
    print('Files to install:')
    for rel, _, _ in changed:
        print(' ', rel)
    if not args.apply:
        print('PREVIEW ONLY. To apply, run: python ATHAR_finish_patch\\apply_patch.py --apply')
        return
    backup_dir = root/'ATHAR_patch_backups'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    for rel, target, _ in changed:
        if target.exists():
            backup = backup_dir/rel
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
    print('Backups:', backup_dir)
    applied = []
    try:
        for rel, target, payload in changed:
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + '.athar_patch.tmp')
            shutil.copy2(payload, temp)
            os.replace(temp, target)
            applied.append((rel, target))
            print('INSTALLED:', rel)
    except Exception:
        print('Installation failed; restoring all modified existing files.')
        for rel, target in reversed(applied):
            saved = backup_dir/rel
            if saved.exists():
                shutil.copy2(saved, target)
            elif target.exists():
                target.unlink()
        raise
    print('SUCCESS: no research data, model weights, website exports or account files were modified.')
    print('Next: python -m pytest tests\\test_phase5_batch_reliability.py tests\\test_athar_release_check.py -q')
    print('Then: python tools\\athar_release_check.py')


if __name__ == '__main__':
    main()
