"""Turning a trending hashtag into something you can actually search for.

A hashtag like "#miniwafflemaker" is not a marketplace query. This module
splits it into words, applies operator-supplied aliases, and filters out terms
that are pure noise (challenges, sounds, dances) or that you should not be
reselling at all (branded goods, regulated categories).
"""

from __future__ import annotations

import re

# Hashtags that trend constantly but describe a format, not a product.
NOISE_TERMS = {
    "fyp", "foryou", "foryoupage", "viral", "trending", "tiktok", "duet",
    "capcut", "storytime", "grwm", "asmr", "dance", "challenge", "comedy",
    "funny", "meme", "pov", "trend", "sound", "edit", "fypage", "xyzbca",
    "tiktokmademebuyit", "amazonfinds", "smallbusiness", "unboxing", "haul",
}

# Categories that are a bad idea to dropship: counterfeit risk, safety
# regulation, or platform bans. Matched as whole words.
RESTRICTED_TERMS = {
    "nike", "adidas", "apple", "airpods", "gucci", "prada", "louisvuitton",
    "disney", "pokemon", "supreme", "rolex", "lego", "stanleycup",
    "vape", "cbd", "nicotine", "medicine", "supplement", "slimming",
    "weightloss", "laser", "taser", "knife", "airsoft", "battery",
    "powerbank", "carseat", "cosmetics", "sunscreen", "contactlens",
}

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
# Splits an acronym from a following word: "LEDLights" -> "LED Lights".
_ACRONYM = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")
_NON_WORD = re.compile(r"[^a-z0-9\s]+")
_SQUASH = re.compile(r"\s+")

# Common compounds, so "#wafflemaker" splits into two real words.
_GLUED = [
    "maker", "holder", "cleaner", "organiser", "organizer", "cutter",
    "warmer", "dryer", "trimmer", "massager", "humidifier", "diffuser",
    "lamp", "light", "brush", "case", "stand", "mount", "bottle", "mat",
    "pillow", "blanket", "tracker", "gadget", "hack", "tool", "kit",
]


def normalise(term: str) -> str:
    """Reduce a raw hashtag to a lowercase, space-separated phrase."""
    term = term.lstrip("#").strip()
    term = _ACRONYM.sub(" ", term)            # LEDLights -> LED Lights
    term = _CAMEL.sub(" ", term)              # miniWaffleMaker -> mini Waffle Maker
    term = _NON_WORD.sub(" ", term.lower())
    term = _split_glued(term)
    return _SQUASH.sub(" ", term).strip()


def _split_glued(term: str) -> str:
    """Insert a space before known trailing nouns in glued-together words."""
    out = []
    for word in term.split():
        for suffix in _GLUED:
            # Check the plural first, so "ledlights" splits on "lights"
            # rather than failing to match the singular "light".
            for candidate in (suffix + "s", suffix):
                if word.endswith(candidate) and len(word) > len(candidate) + 2:
                    word = f"{word[: -len(candidate)]} {candidate}"
                    break
            else:
                continue
            break
        out.append(word)
    return " ".join(out)


def is_noise(term: str) -> bool:
    """True if the term carries no product meaning."""
    words = normalise(term).split()
    if not words:
        return True
    compact = "".join(words)
    if compact in NOISE_TERMS:
        return True
    # Nothing but noise words left once the filler is removed.
    return all(w in NOISE_TERMS for w in words)


def is_restricted(term: str, extra_blocklist: list[str] | None = None) -> bool:
    """True if the term touches a category you should not be sourcing."""
    words = set(normalise(term).split())
    blocked = RESTRICTED_TERMS | {t.lower() for t in (extra_blocklist or [])}
    if words & blocked:
        return True
    # Hashtags glue the brand onto the noun ("nikedunks", "vapejuice"), so a
    # plain set intersection is not enough.
    for word in words:
        for term_ in blocked:
            if len(term_) >= 3 and len(word) > len(term_) and word.startswith(term_):
                return True
            if len(term_) >= 6 and term_ in word:
                return True
    return False


def to_query(term: str, aliases: dict[str, str] | None = None) -> str:
    """Produce the marketplace search string for a trending term."""
    base = normalise(term)
    if aliases:
        if base in aliases:
            return aliases[base].lower()
        compact = base.replace(" ", "")
        if compact in aliases:
            return aliases[compact].lower()
    words = [w for w in base.split() if w not in NOISE_TERMS]
    return " ".join(words) or base


def same_product(a: str, b: str, threshold: float = 0.5) -> bool:
    """Loose check that a supplier title refers to the searched product.

    Uses token overlap rather than string distance, because supplier titles are
    keyword soup ("2024 New Mini Waffle Maker Machine Non-Stick Kitchen").
    """
    a_words = {w for w in normalise(a).split() if w not in NOISE_TERMS}
    b_words = {w for w in normalise(b).split() if w not in NOISE_TERMS}
    if not a_words:
        return False
    return len(a_words & b_words) / len(a_words) >= threshold
