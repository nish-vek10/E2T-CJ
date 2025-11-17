# quick_test_db.py (temporary file in project root)
from src.db_loader import load_monetary_transactions

df = load_monetary_transactions(limit=10)
print(df.head())
