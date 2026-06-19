import requests
from bs4 import BeautifulSoup
import urllib3
from tabulate import tabulate

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = "https://rerait.telangana.gov.in"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": BASE_URL,
}

# Sections to extract: (display title, heading text to match, type)
# type "kv"  -> label/value pairs inside x_panel
# type "tbl" -> <table> inside x_panel
TARGET_SECTIONS = [
    ("Project Information",        "Project Information",           "kv"),
    ("Address for Communication",  "Address Details",               "kv"),
    ("Land Details",               "Land Details",                  "kv"),
    ("Built-Up Area Details",      "Built-Up Area Details",         "kv"),
    ("Development Work",           "Development Work",              "tbl"),
    ("Plot Details",               "Plot Details",                  "tbl"),
]


def get_view_links(session: requests.Session, certificate_no: str) -> list[str]:
    """Search by certificate number and return all PrintPreview hrefs."""
    url = f"{BASE_URL}/searchlist/search?CertficateNo={certificate_no}"
    resp = session.get(url, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "PrintPreview" in href and a.get_text(strip=True).lower() == "view":
            full = href if href.startswith("http") else BASE_URL + href
            links.append(full)
    return links


def find_panel(soup: BeautifulSoup, heading_text: str):
    """Return the container div whose h2/h3 contains heading_text."""
    for tag in soup.find_all(["h2", "h3"]):
        if heading_text.lower() in tag.get_text(strip=True).lower():
            # Prefer x_panel ancestor
            panel = tag.find_parent(class_=lambda c: c and "x_panel" in c)
            if panel:
                return panel
            # Fallback: x_title parent → its parent div (the real section container)
            x_title = tag.parent  # should be x_title or similar wrapper
            container = x_title.parent if x_title else None
            if container and container.name == "div":
                return container
    return None


def extract_kv(panel) -> list[tuple[str, str]]:
    """Extract label/value pairs from a form-group panel."""
    pairs = []
    for form_group in panel.find_all("div", class_="form-group"):
        cols = form_group.find_all("div", class_=lambda c: c and "col-md-3" in c)
        # cols come in pairs: [label, value, label, value] or [label, value]
        i = 0
        while i + 1 < len(cols):
            label_tag = cols[i].find("label")
            label = label_tag.get_text(strip=True) if label_tag else cols[i].get_text(strip=True)
            value = cols[i + 1].get_text(strip=True)
            if label:
                pairs.append((label, value))
            i += 2
    return pairs


def extract_table(panel) -> tuple[list[str], list[list[str]]]:
    """Extract headers and rows from the first <table> in a panel."""
    table = panel.find("table")
    if not table:
        return [], []

    headers = []
    rows = []
    for tr in table.find_all("tr"):
        ths = tr.find_all("th")
        tds = tr.find_all("td")
        if ths and not headers:
            headers = [th.get_text(strip=True) for th in ths]
        elif tds:
            rows.append([td.get_text(separator=" ", strip=True) for td in tds])
    return headers, rows


def format_section(title: str, section_type: str, panel) -> str:
    """Return a section as a formatted string (for writing to file)."""
    lines = []
    lines.append(f"\n{'━' * 70}")
    lines.append(f"  {title.upper()}")
    lines.append(f"{'━' * 70}")

    if section_type == "kv":
        pairs = extract_kv(panel)
        if pairs:
            lines.append(tabulate(pairs, headers=["Field", "Value"], tablefmt="rounded_outline"))
        else:
            lines.append("  (no data found)")

    elif section_type == "tbl":
        headers, rows = extract_table(panel)
        if rows:
            lines.append(tabulate(rows, headers=headers, tablefmt="rounded_outline"))
        else:
            lines.append("  (no records)")

    return "\n".join(lines)


def print_section(title: str, section_type: str, panel) -> None:
    """Print a section as a formatted table."""
    print(format_section(title, section_type, panel))


def scrape_to_string(session: requests.Session, url: str) -> str:
    """Fetch the PrintPreview page and return all targeted sections as a string."""
    resp = session.get(url, timeout=30)
    resp.raise_for_status()

    if "An error occurred" in resp.text:
        return "[!] Server returned an error — URL may have expired or session invalid.\n"

    soup = BeautifulSoup(resp.text, "html.parser")
    lines = []
    lines.append(f"\n{'═' * 70}")
    lines.append(f"  RERA PROJECT DATA")
    lines.append(f"{'═' * 70}")

    for display_title, heading_match, section_type in TARGET_SECTIONS:
        panel = find_panel(soup, heading_match)
        if panel:
            lines.append(format_section(display_title, section_type, panel))
        else:
            lines.append(f"\n[!] Section not found: {display_title}")

    return "\n".join(lines)


def scrape_print_preview(session: requests.Session, url: str) -> None:
    """Fetch the PrintPreview page and extract targeted sections."""
    resp = session.get(url, timeout=30)
    resp.raise_for_status()

    if "An error occurred" in resp.text:
        print("[!] Server returned an error — URL may have expired.")
        return

    soup = BeautifulSoup(resp.text, "html.parser")

    print(f"\n{'═' * 70}")
    print(f"  RERA PROJECT DATA")
    print(f"{'═' * 70}")

    for display_title, heading_match, section_type in TARGET_SECTIONS:
        panel = find_panel(soup, heading_match)
        if panel:
            print_section(display_title, section_type, panel)
        else:
            print(f"\n[!] Section not found: {display_title}")


def main():
    certificate_no = input("Enter Certificate Number (e.g. P00100008875): ").strip()
    if not certificate_no:
        certificate_no = "P00100008875"

    session = requests.Session()
    session.headers.update(HEADERS)
    session.verify = False  # macOS Python SSL cert issue with this gov site

    print(f"\n[*] Searching for certificate: {certificate_no}")
    links = get_view_links(session, certificate_no)

    if not links:
        print("[!] No View links found. The search may require CAPTCHA interaction.")
        direct = input("Paste a PrintPreview URL directly (or press Enter to skip): ").strip()
        if direct:
            scrape_print_preview(session, direct)
        return

    print(f"[+] Found {len(links)} View link(s).")
    for link in links:
        scrape_print_preview(session, link)


if __name__ == "__main__":
    main()
