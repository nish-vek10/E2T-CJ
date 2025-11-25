# src/db_loader.py
import urllib
from typing import Optional

import pandas as pd
from sqlalchemy import create_engine

from .config import (
    SQL_SERVER,
    SQL_DATABASE,
    SQL_USER,
    SQL_PASSWORD,
    LV_MONETARY_TABLE,
)


def make_engine():
    """
    Create a SQLAlchemy engine for SQL Server using pyodbc + ODBC Driver 18.
    """
    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};"
        f"PWD={SQL_PASSWORD};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    params = urllib.parse.quote_plus(conn_str)
    engine = create_engine(f"mssql+pyodbc:///?odbc_connect={params}")
    return engine


def load_monetary_transactions(limit: Optional[int] = None) -> pd.DataFrame:
    """
    Load Lv_monetarytransaction from SQL Server.

    :param limit: optional limit for testing (e.g. 100 rows)
    """
    engine = make_engine()

    base_query = f"SELECT * FROM {LV_MONETARY_TABLE}"
    if limit is not None:
        # For SQL Server: use TOP syntax for limit
        base_query = f"SELECT TOP ({limit}) * FROM {LV_MONETARY_TABLE}"

    print(f"[DB] Running query: {base_query}")
    df = pd.read_sql(base_query, engine)
    print(f"[DB] Loaded {len(df)} rows from {LV_MONETARY_TABLE}")
    return df
