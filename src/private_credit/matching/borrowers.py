"""Pull a borrower name out of the free-text label on a holding.

Filers write labels in two broad styles: segments separated by "|", or one run
of text with categories and industry before the name and loan terms after it.
"""

import html
import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path

# Written by private_credit.matching.categories from the data itself.
CATEGORY_FILE = Path(__file__).with_name("learned_categories.txt")

# Industry and category phrases that appear before a name.
_INDUSTRIES = """
aerospace & defense|air freight & logistics|automobile components|automotive|banks|
beverage, food & tobacco|building products|capital goods|capital markets|chemicals|
commercial & professional services|commercial and professional services|
commercial services & supplies|commercial services and supplies|communications equipment|
construction & engineering|consumer finance|consumer services|consumer staples distribution & retail|
containers & packaging|containers, packaging & glass|distributors|diversified consumer services|diversified financial services|
electrical equipment|energy equipment & services|financial services|fire: finance|food products|
health care equipment & services|health care equipment and services|health care equipment & supplies|
health care providers & services|health care services|health care technology|high tech industries|
household durables|independent power and renewable electricity producers|industrial conglomerates|
insurance|it services|machinery|media|pharmaceuticals, biotechnology & life sciences|
pharmaceuticals & life sciences|pharmaceuticals|professional services|research & consulting services|
services: business|services: consumer|software & services|software and services|software|
specialty distribution|systems software|technology hardware, storage and peripherals|
textiles, apparel and luxury goods|trading companies & distributors|transportation, logistics & supply chain|
advertising|healthcare & pharmaceuticals|entertainment|electric utilities|
wireless telecommunication services|diversified telecommunication services|transportation infrastructure|
hotels, restaurants & leisure|real estate management & development|interactive media & services|
personal care products|life sciences tools & services|packaged foods & meats|multiline retail|
oil, gas & consumable fuels|consumer staples|healthcare|aerospace and defense|food & beverage|
automobiles & components|automobile manufacturers|electronic equipment, instruments & components|
paper & plastic packaging products & materials|transportation: cargo|transportation: consumer|
construction & building|technology - aerospace|diversified support services|environmental services|
health care facilities|health care supplies|industrial machinery|application software|
internet services & infrastructure|asset management & custody banks|healthcare providers & services|insurance services|
consumer products & services|automobiles|business services|wholesale|telecommunications|
trading companies and distributors|household & personal products|
real estate and rental and leasing|office services & supplies|construction and engineering|leisure products|specialty retail|broadline retail
"""
_CATEGORIES = """
debt investments|debt investment|debt securities|equity investments|equity securities|
first lien debt|first-lien debt|first lien senior secured loans|first lien senior secured|
first lien secured debt|first lien loans|secured debt|secured loans|secured loan|
senior secured debt|senior secured loans|controlled investments|portfolio companies|
portfolio company|issuer name|united states of america|united states|usa|
bnk lns|drt lndg lns|brdy sdct lns|flss|apcf llc|apcf spv i, llc|
non-controlled/non-affiliated|non-controlled/affiliated|non-controlled, non-affiliated|
non-affiliated|affiliated|investments|investment|
1st lien/senior secured debt|1st lien/secured loans|2nd lien/sl|1st lien/sl|common and preferred equity investments|
control investments|nc/na investments|nc/a investments|non-control/non-affiliate|non-controlled|
non-controlled/ non-affiliate|non-controlled / non-affiliated|ptfl inv ncna|ptfl inv audax credit bdc, inc.|
inv in ncna prtfl comp flsd|portco. ncna inv.|ncna inv|ncna|bnk lns:|inv|non affiliate|affiliate|non-controlled/non affiliate|investment in|senior secured loan|
first lien senior secured|affiliate investments|warrants & other contractual rights|warrant investments|comeqtypreshares|
ncna ptfl cmp invs|in ncna prtfl comp pe|non-affiliate investments|debt and equity investments|
of shareholder's equity|of net assets|investments made in the|investments made in|canada|italy|ireland|
united kingdom|netherlands|australia
"""


def _phrases(block: str) -> list[str]:
    parts = [p.strip() for p in block.replace("\n", "").split("|") if p.strip()]
    return sorted(parts, key=len, reverse=True)


def _alternatives(phrases: list[str]) -> str:
    # Filers use "&" and "and" interchangeably.
    return "|".join(re.escape(p).replace(r"\ \&\ ", r"\ (?:\&|and)\ ") for p in phrases)


# Categories are stripped only as an unbroken run at the start, so words inside names survive.
_HEAD = re.compile(
    r"[\s,.:/\-\u2013\u2014]*(?:\d+(?:\.\d+)?%|(?:"
    + _alternatives(_phrases(_INDUSTRIES) + _phrases(_CATEGORIES))
    + r")(?!\w))",
    re.IGNORECASE,
)
# Where the loan terms start.
_TAIL = re.compile(
    r"\s(?:-\s|investment type|asset type|commitment type|type of investment|type\b|"
    r"investment (?=first|second|preferred|common)|instrument\b|industry\b|reference rate|"
    r"interest\b|initial term loan|closing date|amendment|second amendment|"
    r"(?:first|second|1st|2nd)[ -](?:lien|out)|term loan|delayed draw|revolv|"
    r"senior secured|unsecured|preferred|common (?:stock|equity|units)|warrant|"
    r"class [a-z0-9]+ units|acquisition date|maturity)",
    re.IGNORECASE,
)
_SUFFIX = re.compile(
    r"\b(?:l\.?l\.?c|inc|incorporated|corp|corporation|l\.?p|ltd|limited|b\.?v|gmbh|plc|"
    r"s\.a\.r\.l|sarl|company|co)\b\.?",
    re.IGNORECASE,
)
# An industry left after a name with no suffix. Only multi-word ones containing "&"
# are removed, so that names such as "Ivanti Software" survive.
_TRAILING = re.compile(
    r"(?<=\w)\s+(?:" + _alternatives([p for p in _phrases(_INDUSTRIES) if " & " in p]) + r")$",
    re.IGNORECASE,
)
_KEY_DROP = {
    "llc",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "lp",
    "ltd",
    "limited",
    "bv",
    "gmbh",
    "plc",
    "sarl",
    "co",
    "company",
    "the",
}


def _strip_head(text: str) -> str:
    while head := _HEAD.match(text):
        rest = text[head.end() :]
        # "Insurance, Inc." is a name, not an industry followed by one.
        if rest.strip(" ,.") and not _SUFFIX.sub("", rest).strip(" ,."):
            break
        text = rest
    return text.lstrip(" ,.:/-")


def _clean(text: str) -> str:
    text = re.sub(r"\([^()]*\)", " ", text)  # (dba ...), (fka ...), (Revolver)
    text = f" {_strip_head(' '.join(text.split()))}"
    tail = _TAIL.search(text)
    if tail:
        text = text[: tail.start()]
    suffixes = list(_SUFFIX.finditer(text))
    if suffixes:
        text = text[: suffixes[-1].end()]
    else:
        text = re.sub(r"(?:\s+(?:\d+|one|two|three))+\s*$", "", text, flags=re.IGNORECASE)
        text = _TRAILING.sub("", text)
    # Some filers write a short name and then the full one: "Acme Acme Holdings".
    text = re.sub(r"^(\w[\w&.,' -]{2,}?),? (?=\1(?!\w))", "", text.strip(" ,;:-|"))
    return text


def has_suffix(name: str) -> bool:
    return bool(_SUFFIX.search(name))


@cache
def _learned() -> tuple[str, ...]:
    if not CATEGORY_FILE.exists():
        return ()
    return tuple(CATEGORY_FILE.read_text(encoding="utf-8").splitlines())


def _strip_learned(name: str, categories: Iterable[str]) -> str:
    ordered = sorted(categories, key=len, reverse=True)
    while True:
        for category in ordered:
            rest = name[len(category) :]
            if name.lower().lstrip('"').startswith(category + " ") and _SUFFIX.sub(
                "", rest := name.lstrip('"')[len(category) :]
            ).strip(' ,.-"'):
                name = rest.lstrip(' ,.:-"')
                break
        else:
            return name


def extract_borrower(label: str, categories: Iterable[str] | None = None) -> str | None:
    """Return the borrower's name as written, or None if no name is found."""
    label = html.unescape(label).replace("[Member]", "")
    label = re.sub(r"(Contractual Rights)(?=[A-Z])", r"\1 ", label)  # filer omits a space
    categories = _learned() if categories is None else tuple(categories)
    segments = [
        c
        for part in re.split(r"\||\s[-\u2013\u2014]\s", label)
        if (c := _strip_learned(_clean(part), categories))
    ]
    if not segments:
        return None
    return next((s for s in segments if _SUFFIX.search(s)), segments[0])


def borrower_key(name: str) -> str:
    """Normalize a name so spelling variants of one borrower compare equal."""
    words = re.findall(r"[a-z0-9]+", name.lower().replace(".", "").replace("'", ""))
    return " ".join(w for w in words if w not in _KEY_DROP)
