import os
import json
import glob
import pandas as pd

from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from colorama import init as colorama_init, Fore, Style


# ============== USER SETTINGS ==============
# Folder where your raw .txt / .json files are stored
INPUT_DIR = r"C:\Users\anish\OneDrive\Desktop\Anish\CRM API\CRM to CJ\CJ_raw_json"

# Full path (including filename) where you want the Excel file to be saved
OUTPUT_XLSX = r"C:\Users\anish\OneDrive\Desktop\Anish\CRM API\CRM to CJ\CJ_raw_json\cj_orders_combined.xlsx"
# ==========================================


# Initialise colour output for Windows / terminals
colorama_init(autoreset=True)


def pretty_print_json(input_path: str):
    """
    Load raw JSON from a file and save a pretty-formatted version
    next to it with '_pretty.json' suffix.
    """
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            raw = f.read().strip()

        data = json.loads(raw)
        pretty_str = json.dumps(data, indent=4)

        base, _ = os.path.splitext(input_path)
        output_path = base + "_pretty.json"

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(pretty_str)

        print(Fore.YELLOW + f"[PRETTY] Saved formatted JSON: {os.path.basename(output_path)}")
    except json.JSONDecodeError as e:
        print(Fore.RED + f"[ERROR] Invalid JSON in {os.path.basename(input_path)}: {e}")
    except Exception as e:
        print(Fore.RED + f"[ERROR] Failed to pretty-print {os.path.basename(input_path)}: {e}")


def load_orders_from_file(file_path: str):
    """Load a single JSON file and return a list of flattened order dicts."""
    with open(file_path, "r", encoding="utf-8") as f:
        raw = f.read().strip()

    data = json.loads(raw)

    # Navigate to orders list: data -> createOrders -> orders
    orders = (
        data.get("data", {})
            .get("createOrders", {})
            .get("orders", [])
    )

    flat_orders = []
    for o in orders:
        flat_orders.append({
            "source_file": os.path.basename(file_path),

            # Top-level fields
            "amount": o.get("amount"),
            "coupon": o.get("coupon"),
            "cjEvent": o.get("cjEvent"),
            "orderId": o.get("orderId"),
            "currency": o.get("currency"),
            "discount": o.get("discount"),
            "eventTime": o.get("eventTime"),
            "submissionId": o.get("submissionId"),
            "orderReceivedTime": o.get("orderReceivedTime"),

            # Nested: advertiser.enterpriseId
            "advertiser_enterpriseId": (o.get("advertiser") or {}).get("enterpriseId"),

            # Nested: actionTracker.id
            "actionTracker_id": (o.get("actionTracker") or {}).get("id"),

            # Nested: verticalParameters.customerStatus
            "customerStatus": (o.get("verticalParameters") or {}).get("customerStatus"),
        })

    return flat_orders


def format_excel(path: str):
    """Add basic styling to the Excel file: header colour, bold, borders, auto-width."""
    wb = load_workbook(path)
    ws = wb.active

    # Header styling
    header_fill = PatternFill(fill_type="solid", fgColor="FFC000")  # gold-ish
    header_font = Font(bold=True, color="000000")
    header_alignment = Alignment(horizontal="center", vertical="center")
    thin = Side(border_style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Style header row
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_alignment
        cell.border = border

    # Style data cells + auto column width
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            cell.border = border
            value = "" if cell.value is None else str(cell.value)
            if len(value) > max_len:
                max_len = len(value)
        ws.column_dimensions[col_letter].width = max_len + 2

    # Freeze header row
    ws.freeze_panes = "A2"

    wb.save(path)
    print(Fore.CYAN + "[STYLE] Excel formatting applied.")


def main():
    print(Style.BRIGHT + Fore.CYAN + "=== CJ JSON → Excel Converter ===")

    # Collect all .txt and .json files in INPUT_DIR
    pattern_txt = os.path.join(INPUT_DIR, "*.txt")
    pattern_json = os.path.join(INPUT_DIR, "*.json")

    files = glob.glob(pattern_txt) + glob.glob(pattern_json)
    if not files:
        print(Fore.RED + f"[ERROR] No .txt or .json files found in: {INPUT_DIR}")
        return

    print(Fore.CYAN + f"[INFO] Found {len(files)} file(s) to process.\n")

    all_rows = []
    for file_path in files:
        fname = os.path.basename(file_path)
        # Create pretty JSON version
        pretty_print_json(file_path)

        try:
            rows = load_orders_from_file(file_path)
            all_rows.extend(rows)
            print(Fore.GREEN + f"[OK] Loaded {len(rows)} orders from {fname}")
        except json.JSONDecodeError as e:
            print(Fore.RED + f"[ERROR] JSON decode failed for {fname}: {e}")
        except Exception as e:
            print(Fore.RED + f"[ERROR] Failed to process {fname}: {e}")

    if not all_rows:
        print(Fore.RED + "[ERROR] No orders found in any file.")
        return

    # Create DataFrame
    df = pd.DataFrame(all_rows)

    # Remove duplicate orders (same orderId)
    if "orderId" in df.columns:
        before = len(df)
        df = df.drop_duplicates(subset=["orderId"], keep="first")
        after = len(df)
        print(Fore.MAGENTA + f"[DEDUP] Removed {before - after} duplicate rows based on orderId.")

    # Optional: sort by eventTime if present
    if "eventTime" in df.columns:
        df = df.sort_values(by="eventTime")

    # Save to Excel as a clean table
    os.makedirs(os.path.dirname(OUTPUT_XLSX), exist_ok=True)
    df.to_excel(OUTPUT_XLSX, index=False)
    print(Fore.GREEN + f"[DONE] Saved {len(df)} unique row(s) to Excel: {OUTPUT_XLSX}")

    # Apply styling
    format_excel(OUTPUT_XLSX)

    print(Style.BRIGHT + Fore.CYAN + "\n=== Finished ===")


if __name__ == "__main__":
    main()
