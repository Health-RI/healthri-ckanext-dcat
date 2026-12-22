# SPDX-FileCopyrightText: 2026 Stichting Health-RI
#
# SPDX-License-Identifier: AGPL-3.0-only

"""
The problems of a harvested dataset: one harvest object error per value that an import dropped or a parse did not read.

The message is ``<dataset title or URI> | <dataset|distribution> <URI or title> | property <property> | <reason> (value <value>)``
and at most MAX_MESSAGE characters, so a reader of the harvest job sees on which property of which dataset or
distribution the value was lost, and why. A job with such errors is still ``ok``: the dataset was imported without the
value. Nothing here imports CKAN, so the tests run on the host.
"""

import re
from collections import namedtuple

MAX_MESSAGE = 300
MAX_VALUE = 60
MAX_REASON = 120
MAX_LABEL = 120
DATASET = "dataset"
DISTRIBUTION = "distribution"
_RESOURCE_PATH = re.compile(r"^resources\[(\d+)\]\.(.+)$")


def cut(text, limit):
    text = " ".join(str(text).split())  # one line, no runs of spaces
    return text if len(text) <= limit else text[: limit - 3] + "..."


def dataset_label(dataset):
    """The title of a dataset, its URI when it has none."""
    for key in ("title", "uri", "identifier", "name"):
        value = dataset.get(key)
        if value and isinstance(value, str):
            return cut(value, MAX_LABEL)
    return "dataset without a title"


def problem_message(label, kind, locator, prop, reason, value=None):
    """One problem as the harvest object error."""
    value_part = "" if value is None else " (value %s)" % cut(value, MAX_VALUE)
    message = " | ".join(
        [
            cut(label, MAX_LABEL),
            "%s %s" % (kind, cut(locator, MAX_LABEL)),
            "property %s" % cut(prop, MAX_LABEL),
            cut(reason, MAX_REASON) + value_part,
        ]
    )
    return cut(message, MAX_MESSAGE)


def _resource_locator(resource):
    for key in ("title", "uri", "name", "url"):
        value = resource.get(key)
        if value and isinstance(value, str):
            return value
    return "without a URI"


def messages_for_drops(dropped, dataset, kind=DATASET, locator=None):
    """
    The messages of the values that ``call_dropping_invalid_values`` dropped from ``dataset``. A path into a resource
    (``resources[0].size``) names that distribution; ``kind`` and ``locator`` describe a dict that is itself a
    resource (the FDP import of a resource).
    """
    label = dataset_label(dataset)
    messages = []
    for path, value, reasons in dropped:
        item_kind, item_locator, prop = kind, locator or dataset.get("uri") or label, path
        match = _RESOURCE_PATH.match(path)
        if match and isinstance(dataset.get("resources"), list):
            index = int(match.group(1))
            resources = dataset["resources"]
            if index < len(resources) and isinstance(resources[index], dict):
                item_kind, item_locator, prop = DISTRIBUTION, _resource_locator(resources[index]), match.group(2)
        reason = reasons[0] if reasons else "not accepted"
        messages.append(problem_message(label, item_kind, item_locator, prop, reason, value))
    return messages


def value_for_message(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return value


# What a profile records of a value it did not read (profiles/base.py report_problem). ``kind`` is decided when the
# message is made: a subject that is a resource of the dataset is a distribution.
Problem = namedtuple("Problem", "subject kind prop reason value")


def messages_for_parse_problems(problems, dataset):
    """
    The messages of the problems about ``dataset`` (its URI or the URI of one of its resources), and the problems
    that are about something else, which stay with the parser.
    """
    resources = [r for r in dataset.get("resources") or [] if isinstance(r, dict)]
    resource_uris = {r.get("uri") for r in resources if r.get("uri")}
    own_uris = {dataset.get("uri")} | resource_uris
    own_uris.discard(None)
    label = dataset_label(dataset)
    messages, rest = [], []
    for problem in problems:
        if problem.subject not in own_uris:
            rest.append(problem)
            continue
        kind = DISTRIBUTION if problem.subject in resource_uris else DATASET
        messages.append(problem_message(label, kind, problem.subject, problem.prop, problem.reason, problem.value))
    return messages, rest
