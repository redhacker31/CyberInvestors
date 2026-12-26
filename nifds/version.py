"""Single source of truth for release version and canonical provider identifiers."""

VERSION = "4.3.0"
USER_AGENT = f"CyberInvestors/{VERSION}"

# Canonical keys stored in the local forecast journal so standalone and unified launchers
# share and score the same records without violating SQLite immutability triggers.
PROVIDER_IDS = {
    "direct": "nse-direct",
    "fyers": "fyers-standard",
    "demo": "demo",
    "folder": "nse-folder",
    "sftp": "nse-cm01",
    "upstox": "upstox",
}

LEGACY_PROVIDER_ALIASES = {
    "nse-folder": ("nse-folder", "NSE folder", "NSE · Local feed"),
    "nse-cm01": ("nse-cm01", "NSE CM01", "NSE CM01 · SFTP"),
    "fyers-standard": ("fyers-standard", "FYERS Standard"),
    "upstox": ("upstox", "Upstox"),
    "nse-direct": ("nse-direct", "NSE Direct"),
    "demo": ("demo", "Demo feed", "Demo"),
}

_LABEL_TO_ID = {
    alias: canonical
    for canonical, aliases in LEGACY_PROVIDER_ALIASES.items()
    for alias in aliases
}


def canonical_provider(label):
    """Map legacy UI labels or mode names to a canonical journal provider identifier."""
    if not isinstance(label, str):
        return str(label)
    if label in PROVIDER_IDS:
        return PROVIDER_IDS[label]
    return _LABEL_TO_ID.get(label, label)


def provider_aliases(label):
    """Return the canonical identifier and any legacy labels stored for the same provider."""
    canonical = canonical_provider(label)
    aliases = LEGACY_PROVIDER_ALIASES.get(canonical, (canonical,))
    return tuple(dict.fromkeys((canonical, *aliases, label)))
