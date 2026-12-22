"""
Import a harvested dataset without the values CKAN rejects.

A remote catalogue can hold a value the metadata schema does not accept, for example a number of
records that is not an integer. Without this module CKAN rejects the whole dataset with a validation
error and the harvest object ends in an error. With it, the harvester imports the dataset without the
values that failed validation and reports each one as an error on the harvest object (see problems.py): the job says
on which property of which dataset or distribution the value was lost.

Only a value is dropped, never the dataset: a dataset that still does not validate afterwards (a
missing title, an unknown organization) is reported with its original error.

Of a list of values (``language: ["en", "xx"]``) only the items the messages quote are dropped, when the
messages quote any; if the dataset still does not validate, or the messages quote none, the whole list is.
"""

import copy
import logging

import ckan.plugins.toolkit as toolkit

log = logging.getLogger(__name__)

# A dataset without one of these cannot be stored, so an error on them is never worked around.
PROTECTED_KEYS = ("id", "name", "title", "owner_org", "type", "state")

def _is_message_list(errors):
    return isinstance(errors, (list, tuple)) and all(isinstance(item, str) for item in errors)


def _quoted_items(items, messages):
    """The items of a list that a CKAN message quotes, such as ``Unexpected choice "xx"``."""
    text = " ".join(messages)
    return [item for item in items if isinstance(item, str) and item and ('"%s"' % item in text or "'%s'" % item in text)]


def without_invalid_values(value, errors, path="", per_item=True):
    """
    Remove from ``value`` (a dict, edited in place) every value that ``errors`` (a CKAN error dict)
    names, and return one ``(path, dropped value, messages)`` tuple per removal.

    With ``per_item`` a list of values loses only the items its messages quote, when they quote some but
    not all; without it, or otherwise, the whole list goes.

    Errors on nested values are followed: a list of dicts (resources, repeating subfields) is matched by
    position. An error that names no value that can be removed (a missing field, a ``__junk`` key, a
    protected key) is left alone, so the caller still sees it when the dataset does not validate.
    """
    dropped = []
    if not isinstance(value, dict) or not isinstance(errors, dict):
        return dropped

    for key, key_errors in errors.items():
        if key.startswith("__") or key not in value:
            continue
        label = "%s.%s" % (path, key) if path else key

        if _is_message_list(key_errors):
            if not path and key in PROTECTED_KEYS:
                continue
            current = value[key]
            if per_item and isinstance(current, list) and len(current) > 1:
                bad = _quoted_items(current, key_errors)
                if bad and len(bad) < len(current):
                    value[key] = [item for item in current if item not in bad]
                    dropped.append(("%s (some of the values)" % label, bad, list(key_errors)))
                    continue
            dropped.append((label, value.pop(key), list(key_errors)))
        elif isinstance(key_errors, (list, tuple)) and isinstance(value[key], list):
            for index, item_errors in enumerate(key_errors):
                if index < len(value[key]):
                    dropped += without_invalid_values(
                        value[key][index], item_errors, "%s[%d]" % (label, index), per_item
                    )
        elif isinstance(key_errors, dict) and isinstance(value[key], dict):
            dropped += without_invalid_values(value[key], key_errors, label, per_item)
    return dropped


def call_dropping_invalid_values(action, context, dataset, before_retry=None):
    """
    Call a CKAN action (``package_create`` or ``package_update``) with ``dataset``. When it fails on
    validation, retry once without the values that failed.

    CKAN rolls the session back when validation fails, which also undoes what the harvester added
    before the call (the harvest object's package id). ``before_retry`` is called without arguments
    after the values are dropped and before the retry, to do that bookkeeping again.

    Returns ``(result, dropped)``: the result of the action, and the dropped values as ``(path, value, messages)``
    tuples (empty when nothing was dropped; see without_invalid_values). ``dataset`` is changed in place to what was
    stored. A dataset that does not validate after the values are dropped raises the original ``ValidationError``.
    """
    try:
        return action(context.copy(), dataset), []
    except toolkit.ValidationError as error:
        # First without the failing items of a list only, then, if that does not validate, without the lists
        attempts = []
        for per_item in (True, False):
            cleaned = copy.deepcopy(dataset)
            dropped = without_invalid_values(cleaned, error.error_dict, per_item=per_item)
            if not dropped:
                raise
            if not any(cleaned == earlier for earlier, _ in attempts):
                attempts.append((cleaned, dropped))

        for number, (cleaned, dropped) in enumerate(attempts, start=1):
            retry_context = context.copy()
            retry_context.pop("__auth_audit", None)
            if before_retry:
                before_retry()
            try:
                result = action(retry_context, cleaned)
            except toolkit.ValidationError:
                if number == len(attempts):
                    raise error
                continue
            break

    dataset.clear()
    dataset.update(cleaned)
    log.warning("imported %s without %d invalid value(s)", dataset.get("id") or "a dataset", len(dropped))
    return result, dropped
