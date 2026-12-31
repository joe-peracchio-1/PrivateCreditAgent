"""Learn category phrases that filers put in front of borrower names.

A phrase that appears before many different company names, where those names
also appear on their own elsewhere, is a category and not part of a name. The
result is saved to a text file so it can be read and corrected by hand.

Rebuild with: python -m private_credit.matching.categories data/raw/*.zip
"""

import sys
from collections import defaultdict

from private_credit.ingest.holdings import load_holdings
from private_credit.matching import borrowers

MIN_NAMES = 3
_NOT_CATEGORIES = {"the"}  # "The Acme Company" next to "Acme Company"


def learn_categories(labels: list[str], min_names: int = MIN_NAMES) -> list[str]:
    names = [borrowers.extract_borrower(label, categories=()) for label in labels]
    # Names trusted as clean: a filer wrote them first, as their own segment.
    known = {
        key
        for label, name in zip(labels, names, strict=True)
        if name
        and "|" in label
        and label.strip().startswith(name)
        and borrowers.has_suffix(name)
        and len((key := borrowers.borrower_key(name)).split()) >= 2
    }
    seen: defaultdict[str, set[str]] = defaultdict(set)
    for name in filter(None, names):
        words = name.split()
        for cut in range(1, len(words) - 1):
            rest = borrowers.borrower_key(" ".join(words[cut:]))
            prefix = " ".join(words[:cut]).lower().strip(' ,-"')
            if rest in known and prefix and prefix not in _NOT_CATEGORIES:
                seen[prefix].add(rest)
    return sorted(prefix for prefix, rests in seen.items() if len(rests) >= min_names)


def main() -> None:
    labels = [h.label for path in sys.argv[1:] for h in load_holdings(path)]
    categories = learn_categories(labels)
    borrowers.CATEGORY_FILE.write_text("\n".join(categories) + "\n", encoding="utf-8")
    print(f"wrote {len(categories)} categories to {borrowers.CATEGORY_FILE}")


if __name__ == "__main__":
    main()
