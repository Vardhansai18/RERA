"""
batch.py — Read input.txt (coordinates | Application_no) and scrape RERA data
for each valid application number, writing one output file per entry named
output/{lat}_{lon}.txt
"""

import os
import sys
import time
import requests
import urllib3

from script import (
    BASE_URL,
    HEADERS,
    get_view_links,
    scrape_to_string,
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

INPUT_FILE  = "input.txt"
OUTPUT_DIR  = "output"
DELAY_SEC   = 1.5   # polite delay between requests to avoid rate limiting


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def is_valid_coord(lat: float, lon: float) -> bool:
    """Reject obvious dummy/placeholder coordinates."""
    # Swap detection: if lat looks like a longitude (>90) skip
    if abs(lat) > 90 or abs(lon) > 180:
        return False
    # Reject near-zero coords (1.0, 4.0 style placeholders)
    if abs(lat) < 5 or abs(lon) < 5:
        return False
    return True


def parse_input(path: str) -> list[tuple[str, str]]:
    """
    Parse input.txt and return list of (coordinates_str, app_no).
    Skips header row, blank app numbers, and invalid coordinates.
    """
    entries = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("coordinates"):  # header
                continue

            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2:
                continue

            coords_str = parts[0]
            app_no     = parts[1]

            if not app_no:          # blank application number → skip
                continue

            # Validate coordinates
            try:
                lat_s, lon_s = coords_str.split("_", 1)
                lat, lon = float(lat_s), float(lon_s)
            except ValueError:
                print(f"  [SKIP line {lineno}] bad coordinate format: {coords_str!r}")
                continue

            if not is_valid_coord(lat, lon):
                print(f"  [SKIP line {lineno}] invalid coords {coords_str} for {app_no}")
                continue

            entries.append((coords_str, app_no))

    return entries


# ---------------------------------------------------------------------------
# Main batch loop
# ---------------------------------------------------------------------------

def run_batch():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    entries = parse_input(INPUT_FILE)
    total   = len(entries)
    print(f"[*] Loaded {total} valid entries from {INPUT_FILE}")

    session = requests.Session()
    session.headers.update(HEADERS)
    session.verify = False

    ok = skipped = failed = 0

    for idx, (coords_str, app_no) in enumerate(entries, 1):
        out_file = os.path.join(OUTPUT_DIR, f"{coords_str}.txt")

        # Resume: skip already-downloaded files
        if os.path.exists(out_file):
            print(f"  [{idx}/{total}] SKIP (exists) {app_no} → {out_file}")
            skipped += 1
            continue

        print(f"  [{idx}/{total}] Fetching {app_no} ({coords_str}) ...", end=" ", flush=True)

        try:
            links = get_view_links(session, app_no)

            if not links:
                msg = f"[!] No View links found for {app_no} (may require CAPTCHA)\n"
                print("NO LINKS")
                with open(out_file, "w", encoding="utf-8") as f:
                    f.write(f"Application No : {app_no}\n")
                    f.write(f"Coordinates    : {coords_str}\n")
                    f.write(msg)
                failed += 1
            else:
                content_parts = [
                    f"Application No : {app_no}",
                    f"Coordinates    : {coords_str}",
                ]
                for link in links:
                    content_parts.append(scrape_to_string(session, link))

                with open(out_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(content_parts))
                print("OK")
                ok += 1

        except requests.exceptions.RequestException as exc:
            print(f"ERROR: {exc}")
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(f"Application No : {app_no}\n")
                f.write(f"Coordinates    : {coords_str}\n")
                f.write(f"[!] Request failed: {exc}\n")
            failed += 1

        time.sleep(DELAY_SEC)

    print(f"\n{'─' * 50}")
    print(f"  Done — OK: {ok}  Skipped: {skipped}  Failed: {failed}  Total: {total}")
    print(f"  Output files in: {os.path.abspath(OUTPUT_DIR)}/")


if __name__ == "__main__":
    run_batch()
