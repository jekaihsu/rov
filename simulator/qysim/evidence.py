"""Evidence records for catalogue parameters.

Reseller listings and engineering estimates stay labelled as such. `published`
marks a model default taken from public literature; it is not an X1 value. A
source that mentions a measurement has to say the value is not an X1 measurement.
There is no `measured` level until a checklist entry records one.
"""
from __future__ import annotations

LEVELS = frozenset({'official', 'reseller', 'published', 'estimated'})
_NOT_A_MEASUREMENT = ('非', '未', '無', '待')


def validate_entry(name, item):
    """Reject a parameter that is shaped like a fact the catalogue does not have."""
    if not isinstance(item, dict):
        raise ValueError(f'{name} must be an evidence record')
    if set(item) != {'value', 'level', 'source'}:
        raise ValueError(f'{name} must have value, level and source')
    level = item['level']
    if level not in LEVELS:
        raise ValueError(f'{name} level {level!r} is not an evidence level')
    source = item['source']
    if not isinstance(source, str) or not source.strip():
        raise ValueError(f'{name} needs a source')
    if '實測' in source and not any(mark in source for mark in _NOT_A_MEASUREMENT):
        raise ValueError(f'{name} mentions 實測 without saying it is not an X1 measurement')
    return item


def validate_catalog(catalog_name, catalog):
    """Check every entry in one parameter catalogue."""
    for name, item in catalog.items():
        validate_entry(f'{catalog_name}.{name}', item)
    return catalog
