"""
The Health-RI metadata model 2.1.0 profile, on the dataset-level properties.

Pure tests: no CKAN database, no scheming plugin. The dataset schema is a small one defined here and handed to
the profile through ``base.get_action``, like the other health profile tests do.
"""
import json
from unittest import mock

import pytest
from rdflib import RDF, XSD, BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS as DCT
from rdflib.namespace import RDFS, SKOS, Namespace

from ckanext.dcat.profiles import HealthRIV21Profile, base

DCAT = Namespace("http://www.w3.org/ns/dcat#")
ADMS = Namespace("http://www.w3.org/ns/adms#")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")
PROV = Namespace("http://www.w3.org/ns/prov#")
EDAM = Namespace("http://edamontology.org/")
SCHEMA = Namespace("https://schema.org/")
HRI = Namespace("https://w3id.org/health-ri/metadata-vocabulary#")
HEALTHDCATAP = Namespace("http://healthdataportal.eu/ns/health#")

DATASET = URIRef("http://example.org/dataset")

LISTED = {"preset": "multiple_text", "validators": "ignore_missing scheming_multiple_text"}
FLUENT = {"preset": "fluent_text", "validators": "fluent_text"}


def _field(name, **extra):
    return {"field_name": name, "label": name, **extra}


SCHEMA_OF_THE_PACK = {
    "scheming_version": 2,
    "dataset_type": "dataset",
    "form_languages": ["en", "nl"],
    "dataset_fields": [
        _field("identifier"),
        _field("alternative_title", **FLUENT),
        _field("has_topic", **LISTED),
        _field("measurement_technique", **LISTED),
        _field("health_condition_of_interest", **LISTED),
        _field("anatomical_location_covered", **LISTED),
        _field("dataset_status"),
        _field("spatial_coverage", repeating_subfields=[_field("uri")]),
        _field("sample", **LISTED),
        _field("provenance", repeating_subfields=[_field("label_translated", **FLUENT)]),
        _field("alternate_identifier", repeating_subfields=[_field("notation"), _field("schema_agency")]),
        _field("was_generated_by", repeating_subfields=[_field("uri"), _field("dct_type", **LISTED)]),
        _field("variables", repeating_subfields=[_field("title_translated"), _field("tables")]),
        _field(
            "publisher",
            repeating_subfields=[
                _field("uri"),
                _field("name"),
                _field("email"),
                _field("url"),
                _field("type"),
                _field("publisher_note", **FLUENT),
                _field("publisher_type", **LISTED),
            ],
        ),
    ],
    "resource_fields": [],
}


def _profile(graph, schema=SCHEMA_OF_THE_PACK):
    with mock.patch.object(base, "get_action", lambda name: lambda ctx, data: schema):
        return HealthRIV21Profile(graph)


def parse(turtle, schema=SCHEMA_OF_THE_PACK):
    graph = Graph().parse(data=turtle, format="turtle")
    return _profile(graph, schema).parse_dataset({"extras": []}, DATASET)


def serialize(dataset_dict, schema=SCHEMA_OF_THE_PACK):
    graph = Graph()
    _profile(graph, schema).graph_from_dataset({"id": "1", "name": "test", **dataset_dict}, DATASET)
    return graph


def values(graph, predicate, subject=DATASET):
    return sorted(graph.objects(subject, predicate), key=str)


PREFIXES = """
@prefix adms: <http://www.w3.org/ns/adms#> .
@prefix dcat: <http://www.w3.org/ns/dcat#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix edam: <http://edamontology.org/> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
@prefix healthdcatap: <http://healthdataportal.eu/ns/health#> .
@prefix hri: <https://w3id.org/health-ri/metadata-vocabulary#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix schema: <https://schema.org/> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""


class TestTheIriLists:
    """The four properties of the model that are lists of IRIs."""

    TURTLE = (
        PREFIXES
        + """
    <http://example.org/dataset> a dcat:Dataset ;
        edam:has_topic <http://edamontology.org/topic_3308> , <http://edamontology.org/topic_0622> ;
        schema:measurementTechnique <http://edamontology.org/topic_3673> ;
        hri:healthConditionOfInterest <http://snomed.info/id/22298006> ;
        hri:anatomicalLocationCovered <http://snomed.info/id/39607008> .
    """
    )

    def test_every_iri_is_parsed_sorted(self):
        dataset = parse(self.TURTLE)

        assert dataset["has_topic"] == ["http://edamontology.org/topic_0622", "http://edamontology.org/topic_3308"]
        assert dataset["measurement_technique"] == ["http://edamontology.org/topic_3673"]
        assert dataset["health_condition_of_interest"] == ["http://snomed.info/id/22298006"]
        assert dataset["anatomical_location_covered"] == ["http://snomed.info/id/39607008"]

    def test_an_iri_outside_the_value_list_is_kept(self):
        dataset = parse(
            PREFIXES + "<http://example.org/dataset> a dcat:Dataset ; edam:has_topic <http://example.org/own-topic> ."
        )

        assert dataset["has_topic"] == ["http://example.org/own-topic"]

    @pytest.mark.parametrize(
        "key, predicate",
        [
            ("has_topic", EDAM.has_topic),
            ("measurement_technique", SCHEMA.measurementTechnique),
            ("health_condition_of_interest", HRI.healthConditionOfInterest),
            ("anatomical_location_covered", HRI.anatomicalLocationCovered),
        ],
    )
    def test_the_iris_are_serialized_as_iris(self, key, predicate):
        graph = serialize({key: ["http://example.org/a", "http://example.org/b"]})

        assert values(graph, predicate) == [URIRef("http://example.org/a"), URIRef("http://example.org/b")]

    def test_a_dataset_without_them_gets_none(self):
        graph = serialize({"title": "x"})

        assert values(graph, EDAM.has_topic) == []
        assert values(graph, HRI.healthConditionOfInterest) == []

    def test_the_prefixes_of_the_model_are_bound(self):
        graph = serialize({"has_topic": ["http://example.org/a"]})

        assert dict(graph.namespaces())["edam"] == URIRef(str(EDAM))
        assert dict(graph.namespaces())["hri"] == URIRef(str(HRI))


class TestAlternativeTitle:
    def test_one_title_per_language_is_parsed(self):
        dataset = parse(
            PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:alternative "Cohort"@en , "Cohorte"@nl .'
        )

        assert dataset["alternative_title"] == {"en": "Cohort", "nl": "Cohorte"}

    def test_a_schema_without_languages_gets_a_list(self):
        schema = {**SCHEMA_OF_THE_PACK, "dataset_fields": [_field("alternative_title", **LISTED)]}

        dataset = parse(PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:alternative "Cohort"@en .', schema)

        assert dataset["alternative_title"] == ["Cohort"]

    def test_the_languages_are_serialized(self):
        graph = serialize({"alternative_title": {"en": "Cohort", "nl": "Cohorte"}})

        assert values(graph, DCT.alternative) == [Literal("Cohort", lang="en"), Literal("Cohorte", lang="nl")]


class TestProvenance:
    def test_every_statement_has_a_text_per_language(self):
        dataset = parse(
            PREFIXES
            + """
        <http://example.org/dataset> a dcat:Dataset ; dct:provenance [
            a dct:ProvenanceStatement ; rdfs:label "Made by hand"@en , "Met de hand gemaakt"@nl ] .
        """
        )

        assert dataset["provenance"] == [{"label_translated": {"en": "Made by hand", "nl": "Met de hand gemaakt"}}]

    def test_a_statement_is_serialized_as_a_provenance_statement(self):
        graph = serialize({"provenance": [{"label_translated": {"en": "Made by hand"}}]})

        (node,) = values(graph, DCT.provenance)
        assert (node, RDF.type, DCT.ProvenanceStatement) in graph
        assert values(graph, RDFS.label, node) == [Literal("Made by hand", lang="en")]

    def test_the_json_of_a_form_is_accepted(self):
        graph = serialize({"provenance": json.dumps([{"label_translated": json.dumps({"en": "Made by hand"})}])})

        assert len(values(graph, DCT.provenance)) == 1

    def test_an_empty_statement_is_not_serialized(self):
        assert values(serialize({"provenance": [{"label_translated": {"en": ""}}]}), DCT.provenance) == []


class TestOtherIdentifiers:
    def test_the_notation_and_the_agency_are_parsed(self):
        dataset = parse(
            PREFIXES
            + """
        <http://example.org/dataset> a dcat:Dataset ; adms:identifier [
            a adms:Identifier ; skos:notation "id-1" ; adms:schemaAgency "An agency" ] .
        """
        )

        assert dataset["alternate_identifier"] == [{"notation": "id-1", "schema_agency": "An agency"}]

    def test_an_identifier_is_serialized_as_an_adms_identifier(self):
        graph = serialize({"alternate_identifier": [{"notation": "id-1", "schema_agency": "An agency"}]})

        (node,) = values(graph, ADMS.identifier)
        assert (node, RDF.type, ADMS.Identifier) in graph
        assert values(graph, SKOS.notation, node) == [Literal("id-1")]
        assert values(graph, ADMS.schemaAgency, node) == [Literal("An agency")]

    def test_an_identifier_without_notation_is_not_serialized(self):
        assert values(serialize({"alternate_identifier": [{"schema_agency": "An agency"}]}), ADMS.identifier) == []


class TestActivities:
    def test_an_activity_has_several_types(self):
        dataset = parse(
            PREFIXES
            + """
        <http://example.org/dataset> a dcat:Dataset ; prov:wasGeneratedBy <http://example.org/activity> .
        <http://example.org/activity> a prov:Activity ;
            dct:type <http://example.org/type-b> , <http://example.org/type-a> .
        """
        )

        assert dataset["was_generated_by"] == [
            {"uri": "http://example.org/activity", "dct_type": ["http://example.org/type-a", "http://example.org/type-b"]}
        ]

    def test_the_activity_is_serialized_with_all_its_types(self):
        graph = serialize(
            {"was_generated_by": [{"uri": "http://example.org/activity", "dct_type": ["http://example.org/t1", "http://example.org/t2"]}]}
        )

        activity = URIRef("http://example.org/activity")
        assert values(graph, PROV.wasGeneratedBy) == [activity]
        assert (activity, RDF.type, PROV.Activity) in graph
        assert values(graph, DCT.type, activity) == [URIRef("http://example.org/t1"), URIRef("http://example.org/t2")]


class TestStatus:
    def test_the_status_is_parsed_and_serialized(self):
        status = "http://publications.europa.eu/resource/authority/dataset-status/DEVELOP"

        dataset = parse(PREFIXES + f"<http://example.org/dataset> a dcat:Dataset ; adms:status <{status}> .")

        assert dataset["dataset_status"] == status
        assert values(serialize({"dataset_status": status}), ADMS.status) == [URIRef(status)]


class TestAgents:
    """The Health-RI model writes the note and the type of a publisher in lower case."""

    TURTLE = (
        PREFIXES
        + """
    <http://example.org/dataset> a dcat:Dataset ; dct:publisher [
        a foaf:Agent ; foaf:name "Publisher"@en ; foaf:mbox "p@example.org" ;
        healthdcatap:publishernote "A note"@en ;
        healthdcatap:publishertype <http://purl.org/adms/publishertype/Company> ] .
    """
    )

    def test_the_note_and_the_type_are_parsed(self):
        (publisher,) = parse(self.TURTLE)["publisher"]

        assert publisher["publisher_note"]["en"] == "A note"
        assert publisher["publisher_type"] == ["http://purl.org/adms/publishertype/Company"]

    def test_the_agent_is_serialized_with_the_shape_of_the_model(self):
        graph = serialize(
            {
                "publisher": [
                    {
                        "name": "Publisher",
                        "email": "p@example.org",
                        "url": "https://example.org/",
                        "publisher_note": {"en": "A note"},
                        "publisher_type": ["http://purl.org/adms/publishertype/Company"],
                    }
                ]
            }
        )

        (agent,) = values(graph, DCT.publisher)
        assert (agent, RDF.type, FOAF.Agent) in graph
        assert values(graph, FOAF.mbox, agent) == [URIRef("mailto:p@example.org")]
        assert values(graph, FOAF.homepage, agent) == [URIRef("https://example.org/")]
        assert values(graph, HEALTHDCATAP.publishernote, agent) == [Literal("A note", lang="en")]
        assert values(graph, HEALTHDCATAP.publishertype, agent) == [URIRef("http://purl.org/adms/publishertype/Company")]
        assert values(graph, HEALTHDCATAP.publisherNote, agent) == []


class TestFieldsOfOtherModels:
    def test_a_field_that_the_schema_lacks_is_dropped(self):
        dataset = parse(
            PREFIXES
            + "<http://example.org/dataset> a dcat:Dataset ; healthdcatap:healthCategory <http://example.org/category> ."
        )

        assert "health_category" not in dataset
        assert not [e for e in dataset.get("extras", []) if e["key"] == "health_category"]


class TestWhatTheModelTypesDifferently:
    def test_a_date_is_written_as_a_date_time_with_a_time_zone(self):
        graph = serialize({"issued": "2024-05-06", "modified": "2024-05-06T10:11:12"})

        assert values(graph, DCT.issued) == [Literal("2024-05-06T00:00:00Z", datatype=XSD.dateTime)]
        assert values(graph, DCT.modified) == [Literal("2024-05-06T10:11:12Z", datatype=XSD.dateTime)]

    def test_a_time_zone_is_kept(self):
        graph = serialize({"modified": "2024-05-06T10:11:12+02:00"})

        assert values(graph, DCT.modified) == [Literal("2024-05-06T10:11:12+02:00", datatype=XSD.dateTime)]

    def test_the_retention_period_is_written_as_date_times(self):
        graph = serialize({"retention_period": [{"start": "2024-01-01", "end": "2030-01-01"}]})

        (period,) = values(graph, HEALTHDCATAP.retentionPeriod)
        assert values(graph, DCAT.startDate, period) == [Literal("2024-01-01T00:00:00Z", datatype=XSD.dateTime)]
        assert values(graph, DCAT.endDate, period) == [Literal("2030-01-01T00:00:00Z", datatype=XSD.dateTime)]

    def test_an_identifier_is_text_not_an_iri(self):
        graph = serialize({"identifier": "https://doi.org/10.5072/x"})

        assert values(graph, DCT.identifier) == [Literal("https://doi.org/10.5072/x")]

    def test_a_sample_is_an_iri(self):
        graph = serialize({"sample": ["https://example.org/sample"]})

        assert values(graph, ADMS.sample) == [URIRef("https://example.org/sample")]

    def test_the_dataset_has_no_dct_has_version(self):
        graph = serialize({"has_version": ["https://example.org/v1"]})

        assert values(graph, DCT.hasVersion) == []
        assert values(graph, DCAT.hasVersion) == [URIRef("https://example.org/v1")]

    def test_the_variables_hang_on_an_iri(self):
        graph = serialize({"variables": [{"title_translated": {"en": "Variables"}, "tables": []}]})

        (variables,) = values(graph, HEALTHDCATAP.hasVariables)
        assert isinstance(variables, URIRef)
        assert not isinstance(variables, BNode)


class TestGeographicalCoverage:
    def test_a_place_is_read_as_an_iri_only(self):
        dataset = parse(
            PREFIXES
            + """
            <http://example.org/dataset> a dcat:Dataset ;
                dct:spatial <https://sws.geonames.org/2750405/> , <http://publications.europa.eu/resource/authority/country/NLD> .
            """
        )

        assert dataset["spatial_coverage"] == [
            {"uri": "http://publications.europa.eu/resource/authority/country/NLD"},
            {"uri": "https://sws.geonames.org/2750405/"},
        ]

    def test_a_location_with_a_geometry_or_a_text_is_not_read(self):
        dataset = parse(
            PREFIXES
            + """
            <http://example.org/dataset> a dcat:Dataset ; dct:spatial [ a dct:Location ; skos:prefLabel "Utrecht" ] , "Netherlands" .
            """
        )

        assert "spatial_coverage" not in dataset

    def test_a_place_is_serialized_as_an_iri(self):
        graph = serialize({"spatial_coverage": [{"uri": "https://sws.geonames.org/2750405/"}]})

        assert values(graph, DCT.spatial) == [URIRef("https://sws.geonames.org/2750405/")]
