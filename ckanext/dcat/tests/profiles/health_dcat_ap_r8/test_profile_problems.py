"""
A value a profile reads as nothing is recorded as a problem of its property and dataset, one per value. Without a
harvest collecting them, the same drop is one log line, and the parse does not fail. Without a CKAN database.
"""

import logging
from unittest import mock

import pytest
from rdflib import Graph

from ckanext.dcat.problems import messages_for_parse_problems
from ckanext.dcat.profiles import EuropeanHealthDCATAPProfile, EuropeanHealthDCATAPR8Profile, base
from ckanext.dcat.tests.profiles.health_dcat_ap_r8.test_euro_health_dcat_ap_r8_profile import (
    DATASET,
    PREFIXES,
    SCHEMA,
)

DATASET_HEAD = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:title "Cohort registry" ; '
ANNOTATION_PREFIXES = "@prefix dqv: <http://www.w3.org/ns/dqv#> .\n@prefix oa: <http://www.w3.org/ns/oa#> .\n"


@pytest.fixture(autouse=True)
def loggers_on():
    """The ckanext.dcat loggers are on for caplog (the CKAN test plugin disables them when it loads test.ini)."""
    for name, logger in logging.root.manager.loggerDict.items():
        if name.startswith("ckanext.dcat") and isinstance(logger, logging.Logger):
            logger.disabled = False


def _parse(turtle, profile_class, problems=None):
    graph = Graph().parse(data=turtle, format="turtle")
    with mock.patch.object(base, "get_action", lambda name: lambda ctx, data: SCHEMA):
        profile = profile_class(graph)
    profile.keep_invalid_values = False
    profile.problems = problems
    return profile.parse_dataset({"extras": []}, DATASET)


# One value a profile of each family cannot keep: the property the message must name.
DROPS = [
    pytest.param(
        EuropeanHealthDCATAPR8Profile,
        DATASET_HEAD + 'dct:identifier "a", "b" .',
        "identifier",
        id="r8-several-values-of-a-single-valued-field",
    ),
    pytest.param(
        EuropeanHealthDCATAPProfile,
        ANNOTATION_PREFIXES
        + DATASET_HEAD
        + "dqv:hasQualityAnnotation [ a oa:Annotation ; oa:hasBody \"text\" ; oa:hasTarget <http://example.org/dataset> ] .",
        "body",
        id="euro-health-annotation-body-not-an-iri",
    ),
    pytest.param(
        EuropeanHealthDCATAPProfile,
        ANNOTATION_PREFIXES
        + DATASET_HEAD
        + "dqv:hasQualityAnnotation [ a oa:Annotation ; oa:hasBody <https://quality.example.org/c/1> ; "
        "oa:hasTarget <http://example.org/t1>, <http://example.org/t2> ] .",
        "oa:hasTarget",
        id="euro-health-several-targets",
    ),
    pytest.param(
        EuropeanHealthDCATAPProfile,
        DATASET_HEAD + '<http://healthdataportal.eu/ns/health#numberOfRecords> "lots" .',
        "numberOfRecords",
        id="base-not-an-integer",
    ),
]


@pytest.mark.parametrize("profile_class, turtle, prop", DROPS)
def test_a_dropped_value_names_its_property_and_its_dataset(profile_class, turtle, prop):
    problems = []
    dataset = _parse(turtle, profile_class, problems)

    assert problems, "the drop was not recorded"
    messages = messages_for_parse_problems(problems, dataset)
    assert any(prop in m and "Cohort registry" in m for m in messages), messages
    assert all(len(m) <= 300 for m in messages)


def test_without_a_harvest_the_drop_is_one_log_line_and_the_parse_goes_on(caplog):
    with caplog.at_level(logging.WARNING):
        dataset = _parse(DATASET_HEAD + 'dct:identifier "a", "b" .', EuropeanHealthDCATAPR8Profile, problems=None)

    assert dataset["identifier"] == "a"
    lines = [r.getMessage() for r in caplog.records if "identifier" in r.getMessage()]
    assert len(lines) == 1, lines
    assert "'a'" in lines[0] and "'b'" in lines[0]
