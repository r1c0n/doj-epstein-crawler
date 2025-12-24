import os
import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urlunparse, unquote, urljoin

BASE_URL = "https://www.justice.gov/epstein/court-records"
ROOT = "download"
CHECKPOINT_FILE = "checkpoint.txt"

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; DOJ-Epstein-Crawler/2.0)"}


def sanitize(name):
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name[:180]


def is_doc(url):
    return url.lower().endswith((".pdf"))


def load_checkpoint():
    if not os.path.exists(CHECKPOINT_FILE):
        return 0
    try:
        with open(CHECKPOINT_FILE, "r") as f:
            return int(f.read().strip())
    except Exception:
        return 0


def save_checkpoint(case_number):
    with open(CHECKPOINT_FILE, "w") as f:
        f.write(str(case_number))


def download(url, folder):
    parsed = urlparse(url)
    clean_url = urlunparse(parsed._replace(fragment=""))

    os.makedirs(folder, exist_ok=True)

    filename = os.path.basename(parsed.path)
    filename = unquote(filename)

    path = os.path.join(folder, filename)

    if os.path.exists(path):
        print(f"    [SKIP] {filename}")
        return "skipped"

    try:
        r = requests.get(clean_url, headers=HEADERS, stream=True)
        if r.status_code == 404:
            print(f"    [404 ] {filename} (skipped)")
            return "skipped"

        r.raise_for_status()

        print(f"    [DOWN] {filename}")
        with open(path, "wb") as f:
            for chunk in r.iter_content(8192):
                if chunk:
                    f.write(chunk)

        return "downloaded"

    except requests.RequestException as e:
        print(f"    [FAIL] {filename} ({e})")
        return "skipped"


def crawl():
    os.makedirs(ROOT, exist_ok=True)

    if not os.path.exists(CHECKPOINT_FILE):
        try:
            with open(CHECKPOINT_FILE, "w") as f:
                f.write("0")
        except OSError:
            pass

    last_completed = load_checkpoint()
    print(f"Resuming after case {last_completed}")

    html = requests.get(BASE_URL, headers=HEADERS).text
    soup = BeautifulSoup(html, "html.parser")

    region = soup.select_one("div.layout__region.layout__region--second")
    if not region:
        raise RuntimeError("layout__region--second not found")

    accordions = region.select("div.usa-accordion.usa-accordion--bordered")
    if not accordions:
        raise RuntimeError("No accordions found")

    case_count = 0
    downloaded_files = 0
    skipped_files = 0

    for accordion in accordions:
        buttons = accordion.select("button.usa-accordion__button")

        for button in buttons:
            title = sanitize(button.get_text(strip=True))

            content = button.parent.find_next_sibling(
                "div", class_="usa-accordion__content"
            )
            if not content:
                continue

            case_count += 1

            if case_count <= last_completed:
                continue  # already completed

            case_dir = os.path.join(ROOT, title)
            print(f"\n=== CASE {case_count}: {title} ===")
            links = content.select("a[href]")
            if not links:
                print("    [INFO] No documents")
                save_checkpoint(case_count)
                continue

            for a in links:
                url = urljoin(BASE_URL, a["href"])
                if is_doc(url):
                    status = download(url, case_dir)
                    if status == "downloaded":
                        downloaded_files += 1
                    else:
                        skipped_files += 1

            save_checkpoint(case_count)

    if case_count == 0:
        raise RuntimeError("Zero cases found - page structure changed")

    print(f"\nCompleted: {case_count} cases processed")
    print(f"Total files downloaded: {downloaded_files}")
    print(f"Total files skipped (likely 404): {skipped_files}")


if __name__ == "__main__":
    crawl()
