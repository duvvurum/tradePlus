import pathlib

from src.core.config import load_tickers
from src.core.database_manager import StockDatabase
db = StockDatabase()
status = db.get_status_manifest_path()
p = pathlib.Path(status)
print('Status file:', status)
if p.exists():
    p.unlink()
    print('Deleted status file to force update.')
else:
    print('No status file present.')

tickers = load_tickers()
print('Loaded', len(tickers), 'tickers.')
if not tickers:
    print('No tickers to update.')
else:
    db.update_database(tickers)
