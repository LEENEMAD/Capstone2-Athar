"""Install ATHAR candidate comparison without overwriting unrelated changes.

Put this script with CandidateCompare.jsx and candidate-compare.css in the ATHAR root,
then run: python apply_candidate_comparison.py
"""
from pathlib import Path
from datetime import datetime
import shutil

root = Path.cwd()
src = root / 'ATHAR-web' / 'frontend' / 'src'
app_path = src / 'App.jsx'
import_line = "import CandidateCompare from './CandidateCompare'"
anchor = '          <p className="note">\n            Scores are model ranking scores, not probabilities'
insert = '          <CandidateCompare candidates={data.candidates} />\n'

if not app_path.is_file():
    raise SystemExit('ERROR: Run from ATHAR root (ATHAR-web/frontend/src/App.jsx was not found).')
for filename in ('CandidateCompare.jsx', 'candidate-compare.css'):
    if not (root / filename).is_file():
        raise SystemExit(f'ERROR: {filename} must be extracted beside this installer.')
app = app_path.read_text(encoding='utf-8')
if import_line in app or '<CandidateCompare ' in app:
    raise SystemExit('Comparison component already installed; no changes made.')
if anchor not in app:
    raise SystemExit('ERROR: Could not find the Results note in App.jsx. No changes made; preserve your local edits.')
if "import ProfilePage from './profile'" not in app:
    raise SystemExit('ERROR: App.jsx import structure is unexpected. No changes made.')
for filename in ('CandidateCompare.jsx', 'candidate-compare.css'):
    if (src / filename).exists():
        raise SystemExit(f'ERROR: {filename} already exists in src. No changes made.')

backup = root / 'ATHAR-backups' / ('candidate-comparison-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(parents=True, exist_ok=False)
shutil.copy2(app_path, backup / 'App.jsx')
for filename in ('CandidateCompare.jsx', 'candidate-compare.css'):
    shutil.copy2(root / filename, src / filename)
app = app.replace("import ProfilePage from './profile'", "import ProfilePage from './profile'\n" + import_line, 1)
app = app.replace(anchor, insert + anchor, 1)
app_path.write_text(app, encoding='utf-8')
print('Installed: drug candidate comparison tool on disease Results page.')
print('Changed: ATHAR-web/frontend/src/App.jsx')
print('Added: CandidateCompare.jsx, candidate-compare.css')
print('Backup:', backup)
print('Next: cd ATHAR-web\\frontend && npm run build')
