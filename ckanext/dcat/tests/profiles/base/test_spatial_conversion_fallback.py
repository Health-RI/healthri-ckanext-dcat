"""
A spatial value that cannot be converted to the other spatial format is not written in that format, and the drop is
said in the log (report_problem), not left silent. Without a CKAN database.
"""

import logging
from unittest import mock

from rdflib import Graph, URIRef
from rdflib.namespace import DCTERMS

from ckanext.dcat.profiles import RDFProfile
from ckanext.dcat.profiles import base

SPATIAL = URIRef("http://example.org/spatial")


def _write(value, formats="wkt geojson"):
    profile = RDFProfile(Graph())
    with mock.patch.object(base, "config", {"ckanext.dcat.output_spatial_format": formats}):
        profile._add_spatial_value_to_graph(SPATIAL, DCTERMS.spatial, value)
    return profile.g


def test_a_geojson_that_cannot_be_converted_to_wkt_is_said_in_the_log(caplog):
    # a coordinates member that is not a list of numbers: wkt.dumps cannot write it
    with caplog.at_level(logging.WARNING):
        graph = _write('{"type": "Point", "coordinates": "not numbers"}', formats="wkt")

    assert not list(graph.triples((SPATIAL, DCTERMS.spatial, None)))  # no WKT was written for it
    messages = [r.getMessage() for r in caplog.records]
    assert any("spatial" in m and "geometry could not be converted" in m for m in messages), messages


def test_a_convertible_geojson_writes_wkt_and_says_nothing(caplog):
    with caplog.at_level(logging.WARNING):
        graph = _write('{"type": "Point", "coordinates": [4.9, 52.37]}')

    assert len(list(graph.triples((SPATIAL, DCTERMS.spatial, None)))) >= 1
    assert not [r for r in caplog.records if "could not be converted" in r.getMessage()]
