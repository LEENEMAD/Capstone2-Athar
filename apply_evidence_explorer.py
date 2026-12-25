"""Install ATHAR Evidence Explorer into the existing frontend without replacing other features.

Run from the repository root with EvidenceExplorer.jsx and evidence-explorer.css beside this script.
"""
from pathlib import Path
from datetime import datetime
import shutil

root = Path.cwd()
src = root / 'ATHAR-web' / 'frontend' / 'src'
app_file = src / 'App.jsx'
inputs = ('EvidenceExplorer.jsx', 'evidence-explorer.css')
import_line = "import EvidenceExplorer from './EvidenceExplorer'"
anchor = '      <Phase5 data={data} />'

if not app_file.is_file():
    raise SystemExit('ERROR: Run from ATHAR root: ATHAR-web/frontend/src/App.jsx is missing.')
for name in inputs:
    if not (root / name).is_file():
        raise SystemExit(f'ERROR: Extract {name} next to apply_evidence_explorer.py first.')
    if (src / name).exists():
        raise SystemExit(f'ERROR: {name} already exists in the frontend; leaving everything unchanged.')
app = app_file.read_text(encoding='utf-8')
if import_line in app or '<EvidenceExplorer ' in app:
    raise SystemExit('Evidence Explorer already appears installed; no changes made.')
if app.count(anchor) != 1 or "import ProfilePage from './profile'" not in app:
    raise SystemExit('ERROR: App.jsx structure differs from the reviewed version. No changes made.')

backup_dir = root / 'ATHAR-backups' / ('evidence-explorer-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
backup_dir.mkdir(parents=True, exist_ok=False)
shutil.copy2(app_file, backup_dir / 'App.jsx')
for name in inputs:
    shutil.copy2(root / name, src / name)
app = app.replace("import ProfilePage from './profile'",
                  "import ProfilePage from './profile'\n" + import_line, 1)
app = app.replace(anchor, anchor + '\n\n      <EvidenceExplorer data={data} />', 1)
app_file.write_text(app, encoding='utf-8')
print('Evidence Explorer installed on the candidate detail page.')
print('Backed up previous App.jsx to:', backup_dir)
print('Next: cd ATHAR-web\\frontend && npm run build')
