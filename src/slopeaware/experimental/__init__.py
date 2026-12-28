"""Experimental code. Nothing here is imported by production, datasets or the app."""

_TABLES = {}


def derived(base, key, build):
    """`build(base)`, built once per friction registry object and key (registries are immutable;
    the base is kept so its id stays unique)."""
    k = (id(base), key)
    if k not in _TABLES:
        _TABLES.setdefault(k, (base, build(base)))
    return _TABLES[k][1]
