"""Download the filing pages behind a data set, compressed.

    uv run --env-file .env python -m private_credit.ingest.filings \
        data/raw/2026_11_bdc.zip [more.zip]

SEC asks automated clients to say who to contact, so EDGAR_CONTACT_EMAIL must be
set. It is sent only to www.sec.gov. Filings already saved are not fetched again.
"""

import gzip
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from private_credit.ingest.holdings import load_holdings

FOLDER = Path("data") / "filings"
HOST = "www.sec.gov"
PAUSE = 0.5  # seconds between requests, well inside SEC's limit of ten a second


def document_url(filing_url: str) -> str:
    """The page itself, from the link to SEC's viewer that the data set gives."""
    parts = urlsplit(filing_url)
    path = parse_qs(parts.query).get("doc", [parts.path])[0]
    if parts.scheme != "https" or parts.netloc != HOST or not path.startswith("/Archives/"):
        raise ValueError(f"not a filing on {HOST}: {filing_url}")
    return f"https://{HOST}{path}"


def saved_path(accession: str, folder: Path = FOLDER) -> Path:
    return folder / f"{accession}.htm.gz"


class _SameHost(urllib.request.HTTPRedirectHandler):
    """A redirect elsewhere would carry the contact address with it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).netloc != HOST:
            raise urllib.error.HTTPError(newurl, code, "redirect off SEC", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, contact: str, attempts: int = 3) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": f"PrivateCreditResearch {contact}", "Accept-Encoding": "gzip"}
    )
    opener = urllib.request.build_opener(_SameHost)
    for attempt in range(1, attempts + 1):
        try:
            with opener.open(request, timeout=120) as response:
                body = response.read()
                zipped = response.headers.get("Content-Encoding") == "gzip"
                return gzip.decompress(body) if zipped else body
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            refused = getattr(error, "code", None) in (403, 404)
            if refused or attempt == attempts:
                raise
            time.sleep(10 * attempt)
    raise ValueError("attempts must be at least 1")


def download(filings: dict[str, str], contact: str, folder: Path = FOLDER) -> list[str]:
    """Save each accession's page. Returns the accessions that could not be fetched."""
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {a: u for a, u in filings.items() if not saved_path(a, folder).exists()}
    print(f"{len(filings) - len(wanted)} already saved, fetching {len(wanted)}")
    failed, refused = [], 0
    for number, (accession, url) in enumerate(sorted(wanted.items()), 1):
        try:
            body = fetch(document_url(url), contact)
        except (OSError, ValueError) as error:
            print(f"  {accession}: {error}")
            failed.append(accession)
            refused = refused + 1 if getattr(error, "code", None) == 403 else 0
            if refused == 3:
                raise SystemExit("SEC refused three requests in a row; stopping") from error
            continue
        refused = 0
        temporary = folder / f"{accession}.tmp"
        temporary.write_bytes(gzip.compress(body))
        os.replace(temporary, saved_path(accession, folder))
        if number % 25 == 0:
            print(f"  {number} of {len(wanted)}")
        time.sleep(PAUSE)
    return failed


def main() -> None:
    contact = os.environ.get("EDGAR_CONTACT_EMAIL", "").strip()
    if not contact:
        sys.exit("Set EDGAR_CONTACT_EMAIL, for example with: uv run --env-file .env")
    filings = {h.accession: h.filing_url for path in sys.argv[1:] for h in load_holdings(path)}
    failed = download(filings, contact)
    print(f"done; {len(failed)} failed")


if __name__ == "__main__":
    main()
