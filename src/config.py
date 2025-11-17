# src/config.py
import os
from dotenv import load_dotenv
from pathlib import Path

# Load .env from project root
ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"
load_dotenv(ENV_PATH)

# ========== SQL SERVER CONFIG ==========
SQL_SERVER = os.getenv("SQL_SERVER")
SQL_DATABASE = os.getenv("SQL_DATABASE")
SQL_USER = os.getenv("SQL_USER")
SQL_PASSWORD = os.getenv("SQL_PASSWORD")

if not all([SQL_SERVER, SQL_DATABASE, SQL_USER, SQL_PASSWORD]):
    raise RuntimeError("Missing one or more SQL_* env vars in .env")

# ========== CJ CONFIG ==========
CJ_ACCESS_TOKEN = os.getenv("CJ_ACCESS_TOKEN")
CJ_ENTERPRISE_ID = os.getenv("CJ_ENTERPRISE_ID") or "1594199"
CJ_ACTION_ID = os.getenv("CJ_ACTION_ID") or "504472"
CJ_ADVERTISER_ID = os.getenv("CJ_ADVERTISER_ID")

if not CJ_ACCESS_TOKEN:
    raise RuntimeError("CJ_ACCESS_TOKEN is not set in .env")

# ========== SUPABASE CONFIG ==========
SUPABASE_URL = os.getenv("SUPABASE_URL")          # e.g. https://xyzcompany.supabase.co
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")  # service role key preferred

# We will assume a REST table called cj_clicks; change if different
SUPABASE_CJ_CLICKS_TABLE = os.getenv("SUPABASE_CJ_CLICKS_TABLE", "cj_clicks")

# ========== TABLE / COLUMN NAMES ==========

LV_MONETARY_TABLE = "dbo.Lv_monetarytransaction"

# Monetary transaction columns
COL_TX_ID = "Lv_monetarytransactionId"
COL_CREATED_ON = "CreatedOn"
COL_AMOUNT = "Lv_Amount"
COL_NET_USD = "lv_NetDepositUSDValue"
COL_APPROVED = "Lv_TransactionApproved"
COL_ACCOUNT_ID = "lv_accountid"
COL_ACCOUNT_NAME = "lv_accountidName"
COL_TPACCOUNT_NAME = "lv_tpaccountidName"
COL_ADDITIONAL_INFO = "lv_AdditionalInfo"
COL_COMMENT = "Lv_Comment"
COL_CASE_ID = "lv_transactioncaseid"
COL_CURRENCY = "TransactionCurrencyIdName"  # you confirmed this

# OPTIONAL: if at some point you add cjEvent directly into CRM
COL_CJEVENT = "lv_cjevent"   # may not exist yet – we’ll treat it as optional

# OPTIONAL: email column (if you join Account into this table)
COL_EMAIL = "emailaddress1"  # adjust to your actual CRM email column
