import os,sqlite3,sys
from pathlib import Path
source=Path(os.getenv('SALES_DB','runtime/sales.sqlite3'))
target=Path(sys.argv[1])
if target.exists():raise SystemExit('Refusing to overwrite a backup')
with sqlite3.connect(source) as db,sqlite3.connect(target) as backup:db.backup(backup)
os.chmod(target,0o600)
print('SQLite backup completed:',target)
