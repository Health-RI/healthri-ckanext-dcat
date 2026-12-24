"""
The HealthDCAT-AP Release 8 profile, on the dataset-level properties.

Pure tests: no CKAN database, no scheming plugin. The dataset schema is a small one
defined here and handed to the profile through ``base.get_action``, like the other
health profile tests do.
"""
import json
import logging
from unittest import mock

import pytest
from rdflib import RDF, XSD, BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS as DCT
from rdflib.namespace import Namespace

from ckanext.dcat.profiles.r8_authority_codes import AUTHORITY_CODES
from ckanext.dcat.profiles import (
    EuropeanHealthDCATAPProfile,
    EuropeanHealthDCATAPR8Profile,
    base,
)

DCAT = Namespace("http://www.w3.org/ns/dcat#")
SKOS = Namespace("http://www.w3.org/2004/02/skos/core#")
DPV = Namespace("https://w3id.org/dpv#")
DQV = Namespace("http://www.w3.org/ns/dqv#")
OA = Namespace("http://www.w3.org/ns/oa#")
HEALTHDCATAP = Namespace("http://healthdataportal.eu/ns/health#")

CV = Namespace("http://data.europa.eu/m8g/")
TIME = Namespace("http://www.w3.org/2006/time#")
CSVW = Namespace("http://www.w3.org/ns/csvw#")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")
VCARD = Namespace("http://www.w3.org/2006/vcard/ns#")
GEODCATAP = Namespace("http://data.europa.eu/930/")
RDFS = Namespace("http://www.w3.org/2000/01/rdf-schema#")
ODRL = Namespace("http://www.w3.org/ns/odrl/2/")
PROV = Namespace("http://www.w3.org/ns/prov#")

DATASET = URIRef("http://example.org/dataset")


@pytest.fixture(autouse=True)
def _dcat_loggers_enabled():
    """Keep the ckanext.dcat loggers on for the caplog assertions.

    The CKAN pytest plugin loads test.ini with ``logging.config.fileConfig``, whose default
    ``disable_existing_loggers=True`` disables every logger of a module imported before that,
    and the warnings these tests look for would never reach caplog.
    """
    for name, logger in logging.root.manager.loggerDict.items():
        if name.startswith("ckanext.dcat") and isinstance(logger, logging.Logger):
            logger.disabled = False


def _field(name, **extra):
    return {"field_name": name, "label": name, **extra}


LISTED = {"preset": "multiple_text", "validators": "ignore_missing scheming_multiple_text"}


def _agent_subfields(*extra):
    """An agent whose schema declares the email, contact page and telephone of its contact point as lists."""
    return [
        _field(n, **(LISTED if n in ("email", "url", "telephone") else {}))
        for n in ("uri", "name", "name_translated", "email", "url", "type", "publisher_note", *extra)
    ]


CONTACT_POINT = ("telephone", "opening_hours", "special_opening_hours")


SCHEMA = {
    "scheming_version": 2,
    "dataset_type": "dataset",
    "form_languages": ["en", "nl"],
    "dataset_fields": [
        _field("identifier"),
        _field("alternative_title", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("has_structured_data", preset="select", validators="ignore_missing boolean_validator"),
        _field("related_resource", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("source", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("code_values", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("coding_system", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("legal_basis", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("personal_data", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("purpose", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        _field("contact", repeating_subfields=[_field("uri"), _field("name"), _field("email"), _field("url")]),
        _field("publisher", repeating_subfields=_agent_subfields(*CONTACT_POINT)),
        _field("hdab", repeating_subfields=_agent_subfields(*CONTACT_POINT)),
        _field("custodian", repeating_subfields=_agent_subfields(*CONTACT_POINT)),
        _field("hdab_coordinator", repeating_subfields=_agent_subfields(*CONTACT_POINT)),
        _field("variables", repeating_subfields=[_field("title_translated"), _field("tables")]),
        _field("qualified_relation", repeating_subfields=[_field("uri"), _field("relation", **LISTED), _field("role", **LISTED)]),
        _field("qualified_attribution", repeating_subfields=[_field("agent"), _field("role", **LISTED)]),
        _field("provenance"),
    ],
    "resource_fields": [
        _field("access_services", repeating_subfields=[_field("title"), _field("documentation")]),
    ],
}


def _profile(graph, profile_class=EuropeanHealthDCATAPR8Profile, schema=SCHEMA):
    with mock.patch.object(base, "get_action", lambda name: lambda ctx, data: schema):
        return profile_class(graph)


def parse(turtle, profile_class=EuropeanHealthDCATAPR8Profile, schema=SCHEMA):
    graph = Graph().parse(data=turtle, format="turtle")
    return _profile(graph, profile_class, schema).parse_dataset({"extras": []}, DATASET)


def serialize(dataset_dict, profile_class=EuropeanHealthDCATAPR8Profile, schema=SCHEMA):
    graph = Graph()
    _profile(graph, profile_class, schema).graph_from_dataset({"id": "1", "name": "test", **dataset_dict}, DATASET)
    return graph


def values(graph, predicate, subject=DATASET):
    return sorted(graph.objects(subject, predicate), key=str)


PREFIXES = """
@prefix dcat: <http://www.w3.org/ns/dcat#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix dpv: <https://w3id.org/dpv#> .
@prefix healthdcatap: <http://healthdataportal.eu/ns/health#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""


class TestAlternativeTitle:
    def test_every_dct_alternative_is_parsed(self):
        dataset = parse(
            PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:alternative "EU cohort"@en , "EU cohorte"@nl .'
        )

        assert sorted(dataset["alternative_title"]) == ["EU cohort", "EU cohorte"]

    def test_no_alternative_gives_no_field(self):
        assert "alternative_title" not in parse(PREFIXES + "<http://example.org/dataset> a dcat:Dataset .")

    def test_every_alternative_title_is_serialized_as_a_literal(self):
        graph = serialize({"alternative_title": ["EU cohort", "Other"]})

        assert values(graph, DCT.alternative) == [Literal("EU cohort"), Literal("Other")]

    def test_the_value_may_be_a_json_list(self):
        graph = serialize({"alternative_title": '["EU cohort"]'})

        assert values(graph, DCT.alternative) == [Literal("EU cohort")]


class TestHasStructuredData:
    @pytest.mark.parametrize("lexical, expected", [("true", True), ("false", False), ("1", True), ("0", False)])
    def test_the_boolean_is_parsed(self, lexical, expected):
        dataset = parse(
            PREFIXES
            + f'<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hasStructuredData "{lexical}"^^xsd:boolean .'
        )

        assert dataset["has_structured_data"] is expected

    def test_a_value_that_is_not_a_boolean_is_ignored(self):
        dataset = parse(
            PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hasStructuredData "maybe" .'
        )

        assert "has_structured_data" not in dataset

    @pytest.mark.parametrize("value, expected", [(True, True), (False, False), ("true", True), ("False", False)])
    def test_the_boolean_is_serialized_with_its_datatype(self, value, expected):
        graph = serialize({"has_structured_data": value})

        assert values(graph, HEALTHDCATAP.hasStructuredData) == [Literal(expected, datatype=XSD.boolean)]

    @pytest.mark.parametrize("value", [None, ""])
    def test_an_empty_value_is_not_serialized(self, value):
        assert values(serialize({"has_structured_data": value}), HEALTHDCATAP.hasStructuredData) == []


class TestTypedObjects:
    """R8 checks the class of the IRIs behind these properties."""

    @pytest.mark.parametrize(
        "key, predicate, rdf_class",
        [
            ("coding_system", HEALTHDCATAP.hasCodingSystem, DCT.Standard),
            ("legal_basis", DPV.hasLegalBasis, DPV.LegalBasis),
            ("personal_data", DPV.hasPersonalData, DPV.PersonalData),
            ("purpose", DPV.hasPurpose, DPV.Purpose),
        ],
    )
    def test_the_iri_gets_the_range_class(self, key, predicate, rdf_class):
        iri = "http://example.org/thing"

        graph = serialize({key: [iri]})

        assert (URIRef(iri), RDF.type, rdf_class) in graph
        assert values(graph, predicate) == [URIRef(iri)]

    @pytest.mark.parametrize("key", ["health_category", "health_theme"])
    def test_a_vocabulary_concept_iri_is_not_typed(self, key):
        """The EU vocabularies supply the class and the preferred label a typed concept needs."""
        iri = "https://hdeu-dcat.data.health.europa.eu/resource/authority/healthcategories/EHRS"

        graph = serialize({key: [iri]})

        assert not list(graph.objects(URIRef(iri), RDF.type))

    @pytest.mark.parametrize(
        "key, predicate, rdf_class, text_predicate",
        [
            ("coding_system", HEALTHDCATAP.hasCodingSystem, DCT.Standard, DCT.title),
            ("health_category", HEALTHDCATAP.healthCategory, SKOS.Concept, SKOS.prefLabel),
            ("legal_basis", DPV.hasLegalBasis, DPV.LegalBasis, DCT.description),
            ("purpose", DPV.hasPurpose, DPV.Purpose, DCT.description),
        ],
    )
    def test_free_text_becomes_a_typed_node_holding_the_text(self, key, predicate, rdf_class, text_predicate):
        graph = serialize({key: ["Consent under the EHDS"]})

        (node,) = values(graph, predicate)
        assert (node, RDF.type, rdf_class) in graph
        assert values(graph, text_predicate, node) == [Literal("Consent under the EHDS")]

    def test_the_text_of_the_typed_node_is_read_back(self):
        graph = serialize({"legal_basis": ["Consent under the EHDS"]})

        assert _profile(graph).parse_dataset({"extras": []}, DATASET)["legal_basis"] == ["Consent under the EHDS"]

    def test_the_health_dcat_ap_profile_does_not_write_the_types(self):
        graph = serialize({"legal_basis": ["http://example.org/thing"]}, EuropeanHealthDCATAPProfile)

        assert not list(graph.subjects(RDF.type, DPV.LegalBasis))


class TestCodeValues:
    def test_an_iri_is_written_as_a_literal(self):
        graph = serialize({"code_values": ["http://example.org/code/U07.1", "U07.2"]})

        assert values(graph, HEALTHDCATAP.hasCodeValues) == [
            Literal("U07.2"),
            Literal("http://example.org/code/U07.1"),
        ]

    def test_the_health_dcat_ap_profile_still_writes_an_iri(self):
        graph = serialize({"code_values": ["http://example.org/code/U07.1"]}, EuropeanHealthDCATAPProfile)

        assert values(graph, HEALTHDCATAP.hasCodeValues) == [URIRef("http://example.org/code/U07.1")]


class TestQualityAnnotation:
    ANNOTATION = {
        "quality_annotation": [
            {
                "body": "https://quality.example.org/certificates/1",
                "target": "http://example.org/dataset",
                "motivated_by": "http://www.w3.org/ns/dqv#qualityAssessment",
            }
        ]
    }

    def test_it_is_a_quality_certificate(self):
        graph = serialize(self.ANNOTATION)

        (annotation,) = values(graph, DQV.hasQualityAnnotation)
        assert list(graph.objects(annotation, RDF.type)) == [DQV.QualityCertificate]
        assert values(graph, OA.hasBody, annotation) == [URIRef("https://quality.example.org/certificates/1")]

    def test_the_health_dcat_ap_profile_still_writes_an_annotation(self):
        graph = serialize(self.ANNOTATION, EuropeanHealthDCATAPProfile)

        (annotation,) = values(graph, DQV.hasQualityAnnotation)
        assert list(graph.objects(annotation, RDF.type)) == [OA.Annotation]


class TestNotAnR8Property:
    TRUSTED = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:trustedDataHolder "true"^^xsd:boolean .'

    def test_trusted_data_holder_is_not_parsed(self):
        assert "trusted_data_holder" not in parse(self.TRUSTED)

    def test_the_health_dcat_ap_profile_parses_it(self):
        assert parse(self.TRUSTED, EuropeanHealthDCATAPProfile)["trusted_data_holder"] is True


class TestSingleValuedFields:
    """The field keeps one value (the first), and a warning says when others are dropped."""

    def test_several_identifiers_give_a_warning_and_one_value(self, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:identifier "a", "b" .')

        assert dataset["identifier"] == "a"
        assert any("identifier" in r.getMessage() and "only the first is kept" in r.getMessage() for r in caplog.records)

    def test_several_types_give_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(
                PREFIXES
                + "<http://example.org/dataset> a dcat:Dataset ; dct:type <http://example.org/t1>, <http://example.org/t2> ."
            )

        assert any("dcat_type" in r.getMessage() for r in caplog.records)

    def test_several_landing_pages_give_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(
                PREFIXES
                + "<http://example.org/dataset> a dcat:Dataset ; dcat:landingPage <http://example.org/p1>, <http://example.org/p2> ."
            )

        assert any("landingPage" in r.getMessage() for r in caplog.records)

    def test_one_value_gives_no_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:identifier "a" ; dct:type <http://example.org/t1> .')

        assert not caplog.records


AGENT_PREFIXES = PREFIXES + """
@prefix cv: <http://data.europa.eu/m8g/> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
@prefix geodcatap: <http://data.europa.eu/930/> .
@prefix time: <http://www.w3.org/2006/time#> .
"""

HDAB_TTL = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ;
    healthdcatap:hdab <http://example.org/hdab> ;
    healthdcatap:hdabCoordinator <http://example.org/coordinator> ;
    geodcatap:custodian <http://example.org/custodian> .

<http://example.org/hdab> a foaf:Agent ;
    foaf:name "Belgian HDAB"@en ;
    cv:contactPoint [
        a cv:ContactPoint ;
        cv:email "hdab@example.org" ;
        cv:contactPage <https://example.org/contact> ;
        cv:telephone "+32 2 555 0102" ;
        cv:openingHours [ a time:TemporalEntity ; dct:description "Weekdays 08:30-16:30"@en ;
                          cv:frequency <http://publications.europa.eu/resource/authority/frequency/DAILY> ] ;
        cv:specialOpeningHoursSpecification [ a time:TemporalEntity ; dct:description "Closed on holidays"@en ]
    ] .

<http://example.org/coordinator> a foaf:Agent ; foaf:name "Coordinator" ;
    cv:contactPoint [ a cv:ContactPoint ; cv:email "coordinator@example.org" ] .
<http://example.org/custodian> a foaf:Agent ; foaf:name "Custodian" ;
    cv:contactPoint [ a cv:ContactPoint ; cv:contactPage <https://example.org/custodian> ] .
"""


class TestHealthAgents:
    def test_the_contact_point_is_read_into_the_flat_subfields(self):
        (hdab,) = parse(HDAB_TTL)["hdab"]

        assert hdab["email"] == ["hdab@example.org"]
        assert hdab["url"] == ["https://example.org/contact"]
        assert hdab["telephone"] == ["+32 2 555 0102"]
        assert hdab["opening_hours"] == [
            {
                "description_translated": {"en": "Weekdays 08:30-16:30"},
                "frequency": ["http://publications.europa.eu/resource/authority/frequency/DAILY"],
            }
        ]
        assert hdab["special_opening_hours"] == [{"description_translated": {"en": "Closed on holidays"}}]

    def test_the_custodian_and_the_coordinator_are_parsed(self):
        dataset = parse(HDAB_TTL)

        assert dataset["hdab_coordinator"][0]["email"] == ["coordinator@example.org"]
        assert dataset["custodian"][0]["url"] == ["https://example.org/custodian"]
        assert dataset["custodian"][0]["name"] == "Custodian"

    def test_an_agent_without_a_contact_point_keeps_what_the_base_parse_gives(self):
        dataset = parse(
            AGENT_PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hdab <http://example.org/a> . '
            '<http://example.org/a> a foaf:Agent ; foaf:name "A" ; foaf:mbox <mailto:a@example.org> .'
        )

        (hdab,) = dataset["hdab"]
        assert hdab["email"] == ["a@example.org"]
        assert "telephone" not in hdab

    def test_several_contact_points_give_a_warning_and_the_first_is_read(self, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(
                AGENT_PREFIXES
                + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hdab <http://example.org/a> . '
                '<http://example.org/a> a foaf:Agent ; foaf:name "A" ; cv:contactPoint [ cv:email "a@example.org" ] , [ cv:email "b@example.org" ] .'
            )

        assert dataset["hdab"][0]["email"] == ["a@example.org"]
        assert any("cv:contactPoint" in r.getMessage() for r in caplog.records)

    AGENT = {
        "uri": "http://example.org/hdab",
        "name": "Belgian HDAB",
        "name_translated": {"en": "Belgian HDAB"},
        "email": ["hdab@example.org"],
        "url": ["https://example.org/contact"],
        "telephone": ["+32 2 555 0102"],
        "opening_hours": [
            {
                "description_translated": {"en": "Weekdays 08:30-16:30"},
                "frequency": ["http://publications.europa.eu/resource/authority/frequency/DAILY"],
            }
        ],
        "special_opening_hours": [{"description_translated": {"en": "Closed on holidays"}}],
    }

    def test_each_health_agent_gets_exactly_one_contact_point(self):
        graph = serialize(
            {
                "hdab": [self.AGENT],
                "custodian": [{**self.AGENT, "uri": "http://example.org/custodian"}],
                "hdab_coordinator": [{**self.AGENT, "uri": "http://example.org/coordinator"}],
            }
        )

        for predicate in (HEALTHDCATAP.hdab, GEODCATAP.custodian, HEALTHDCATAP.hdabCoordinator):
            (agent,) = values(graph, predicate)
            (contact_point,) = values(graph, CV.contactPoint, agent)
            assert (contact_point, RDF.type, CV.ContactPoint) in graph

    def test_an_agent_in_two_roles_still_has_one_contact_point(self):
        graph = serialize({"hdab": [self.AGENT], "custodian": [self.AGENT]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, GEODCATAP.custodian) == [agent]
        assert len(values(graph, CV.contactPoint, agent)) == 1

    def test_the_contact_point_holds_the_email_the_page_and_the_telephone(self):
        graph = serialize({"hdab": [self.AGENT]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        assert values(graph, CV.email, contact_point) == [Literal("hdab@example.org")]
        assert values(graph, CV.contactPage, contact_point) == [URIRef("https://example.org/contact")]
        assert values(graph, CV.telephone, contact_point) == [Literal("+32 2 555 0102")]

    def test_the_flat_vcard_and_foaf_terms_are_not_written(self):
        graph = serialize({"hdab": [self.AGENT]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, VCARD.hasEmail, agent) == []
        assert values(graph, FOAF.homepage, agent) == []

    def test_the_agent_keeps_its_name(self):
        graph = serialize({"hdab": [self.AGENT]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, FOAF.name, agent) == [Literal("Belgian HDAB", lang="en")]

    def test_the_health_dcat_ap_profile_still_writes_the_flat_terms(self):
        graph = serialize({"hdab": [self.AGENT]}, EuropeanHealthDCATAPProfile)

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, VCARD.hasEmail, agent)
        assert values(graph, CV.contactPoint, agent) == []

    def test_an_agent_without_contact_data_gets_no_contact_point(self):
        graph = serialize({"hdab": [{"uri": "http://example.org/hdab", "name": "Belgian HDAB"}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, CV.contactPoint, agent) == []

    def test_an_agent_without_a_uri_gets_a_blank_node_with_its_contact_point(self):
        graph = serialize({"hdab": [{"name": "Anonymous", "email": "x@example.org"}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, CV.contactPoint, agent)

    def test_the_opening_hours_are_temporal_entities(self):
        graph = serialize({"hdab": [self.AGENT]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        (hours,) = values(graph, CV.openingHours, contact_point)
        (special,) = values(graph, CV.specialOpeningHoursSpecification, contact_point)
        assert (hours, RDF.type, TIME.TemporalEntity) in graph
        assert values(graph, DCT.description, hours) == [Literal("Weekdays 08:30-16:30", lang="en")]
        frequency = URIRef("http://publications.europa.eu/resource/authority/frequency/DAILY")
        assert values(graph, CV.frequency, hours) == [frequency]
        assert (frequency, RDF.type, DCT.Frequency) in graph
        assert values(graph, DCT.description, special) == [Literal("Closed on holidays", lang="en")]

    def test_the_parse_of_the_serialization_gives_the_agent_back(self):
        graph = serialize({"hdab": [self.AGENT]})

        (parsed,) = _profile(graph).parse_dataset({"extras": []}, DATASET)["hdab"]

        for key in ("email", "url", "telephone", "opening_hours", "special_opening_hours", "name"):
            assert parsed[key] == self.AGENT[key], key


class TestPublisherNote:
    def test_the_note_is_written_on_dct_description_in_the_default_language(self, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize(
                {"publisher": [{"uri": "http://example.org/p", "name": "P", "email": "p@example.org",
                                "publisher_note": {"nl": "Elk kwartaal", "en": "Maintained quarterly"}}]}
            )

        (publisher,) = values(graph, DCT.publisher)
        assert values(graph, DCT.description, publisher) == [Literal("Maintained quarterly", lang="en")]
        assert values(graph, HEALTHDCATAP.publisherNote, publisher) == []
        assert any("publisher note" in r.getMessage() and "one dct:description" in r.getMessage() for r in caplog.records)

    def test_a_note_in_one_language_is_written_without_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"publisher": [{"uri": "http://example.org/p", "name": "P", "publisher_note": {"nl": "Elk kwartaal"}}]})

        (publisher,) = values(graph, DCT.publisher)
        assert values(graph, DCT.description, publisher) == [Literal("Elk kwartaal", lang="nl")]
        assert not caplog.records

    def test_the_health_dcat_ap_profile_writes_the_legacy_predicate(self):
        graph = serialize(
            {"publisher": [{"uri": "http://example.org/p", "name": "P", "publisher_note": {"en": "Note"}}]},
            EuropeanHealthDCATAPProfile,
        )

        (publisher,) = values(graph, DCT.publisher)
        assert values(graph, HEALTHDCATAP.publisherNote, publisher) == [Literal("Note", lang="en")]

    def test_dct_description_is_read_as_the_note(self):
        graph = Graph().parse(
            data=AGENT_PREFIXES + '<http://example.org/dataset> dct:publisher <http://example.org/p> . '
            '<http://example.org/p> a foaf:Agent ; foaf:name "P" ; dct:description "Maintained quarterly"@en .',
            format="turtle",
        )

        (publisher,) = _profile(graph)._agents_details(DATASET, DCT.publisher)

        assert publisher["publisher_note"]["en"] == "Maintained quarterly"

    def test_only_the_publisher_reads_dct_description_as_a_note(self):
        graph = Graph().parse(
            data=AGENT_PREFIXES + '<http://example.org/dataset> healthdcatap:hdab <http://example.org/p> . '
            '<http://example.org/p> a foaf:Agent ; foaf:name "P" ; dct:description "Not a note"@en .',
            format="turtle",
        )

        (hdab,) = _profile(graph)._agents_details(DATASET, HEALTHDCATAP.hdab)

        assert "publisher_note" not in hdab or not any(hdab["publisher_note"].values())


VARIABLES_TTL = AGENT_PREFIXES + """
@prefix csvw: <http://www.w3.org/ns/csvw#> .
<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hasVariables <http://example.org/vars> .
<http://example.org/vars> a csvw:TableGroup ; dct:title "Variables"@en ; csvw:table <http://example.org/table> .
<http://example.org/table> a csvw:Table ; dct:title "Inventory"@en ; dcat:keyword "oncology"@en , "csvw"@en ;
    csvw:url <https://example.org/variables.csv> ; csvw:column <http://example.org/c1> , <http://example.org/c2> .
<http://example.org/c1> a csvw:Column ; csvw:name "patientId" ; csvw:title "Patient identifier"@en ;
    csvw:datatype "string" ; dct:description "Pseudonymised identifier"@en ; csvw:propertyUrl <http://purl.org/dc/terms/identifier> .
<http://example.org/c2> a csvw:Column ; csvw:name "alive" ; csvw:title "Alive"@en ; csvw:datatype "boolean" ;
    dct:description "Vital status"@en .
"""


class TestVariables:
    def test_the_table_group_is_parsed_with_its_tables_and_columns(self):
        (group,) = parse(VARIABLES_TTL)["variables"]

        assert group["title_translated"] == {"en": "Variables"}
        (table,) = group["tables"]
        assert table["title_translated"] == {"en": "Inventory"}
        assert table["keyword"] == ["csvw", "oncology"]
        assert table["url"] == "https://example.org/variables.csv"
        first, second = table["columns"]
        assert first["name"] == "alive" and second["name"] == "patientId"
        assert second["title_translated"] == {"en": "Patient identifier"}
        assert second["description_translated"] == {"en": "Pseudonymised identifier"}
        assert second["datatype"] == "string"
        assert second["property_url"] == "http://purl.org/dc/terms/identifier"
        assert "property_url" not in first

    def test_a_dataset_without_variables_has_no_field(self):
        assert "variables" not in parse(PREFIXES + "<http://example.org/dataset> a dcat:Dataset .")

    def test_the_serialization_is_a_csvw_table_group(self):
        graph = serialize({"variables": parse(VARIABLES_TTL)["variables"]})

        (group,) = values(graph, HEALTHDCATAP.hasVariables)
        assert (group, RDF.type, CSVW.TableGroup) in graph
        assert values(graph, DCT.title, group) == [Literal("Variables", lang="en")]
        (table,) = values(graph, CSVW.table, group)
        assert (table, RDF.type, CSVW.Table) in graph
        assert values(graph, CSVW.url, table) == [URIRef("https://example.org/variables.csv")]
        columns = values(graph, CSVW.column, table)
        assert len(columns) == 2 and all((c, RDF.type, CSVW.Column) in graph for c in columns)
        patient = next(c for c in columns if Literal("patientId") in graph.objects(c, CSVW.name))
        assert values(graph, CSVW.title, patient) == [Literal("Patient identifier", lang="en")]
        assert values(graph, DCT.description, patient) == [Literal("Pseudonymised identifier", lang="en")]
        assert values(graph, CSVW.propertyUrl, patient) == [URIRef("http://purl.org/dc/terms/identifier")]

    def test_the_parse_of_the_serialization_gives_the_variables_back(self):
        variables = parse(VARIABLES_TTL)["variables"]

        graph = serialize({"variables": variables})

        assert _profile(graph).parse_dataset({"extras": []}, DATASET)["variables"] == variables

    def test_variables_may_be_a_json_string(self):
        graph = serialize({"variables": '[{"title_translated": {"en": "V"}, "tables": []}]'})

        (group,) = values(graph, HEALTHDCATAP.hasVariables)
        assert values(graph, DCT.title, group) == [Literal("V", lang="en")]


class TestDistributionsAndDataServices:
    SERVICE = {
        "uri": "http://example.org/service",
        "title": "Access service",
        "documentation": ["https://example.org/docs"],
        "access_rights": "http://publications.europa.eu/resource/authority/access-right/RESTRICTED",
    }

    def _distribution(self, **extra):
        return {
            "resources": [
                {"id": "r1", "uri": "http://example.org/dist", "url": "http://example.org/file", **extra}
            ]
        }

    def test_the_data_service_documentation_is_written_as_foaf_page(self):
        graph = serialize(self._distribution(access_services=[self.SERVICE]))

        assert values(graph, FOAF.page, URIRef("http://example.org/service")) == [URIRef("https://example.org/docs")]

    def test_the_documentation_is_written_for_a_service_without_a_uri(self):
        service = {"title": "Anonymous", "documentation": ["https://example.org/docs"]}

        graph = serialize(self._distribution(access_services=[service]))

        (node,) = values(graph, DCAT.accessService, URIRef("http://example.org/dist"))
        assert values(graph, FOAF.page, node) == [URIRef("https://example.org/docs")]

    def test_the_access_rights_iri_of_a_data_service_is_a_rights_statement(self):
        graph = serialize(self._distribution(access_services=[self.SERVICE]))

        assert (
            URIRef("http://publications.europa.eu/resource/authority/access-right/RESTRICTED"),
            RDF.type,
            DCT.RightsStatement,
        ) in graph

    def test_free_text_access_rights_become_a_labelled_rights_statement_node(self):
        service = {**self.SERVICE, "access_rights": "Only for approved researchers"}

        graph = serialize(self._distribution(access_services=[service]))

        (statement,) = values(graph, DCT.accessRights, URIRef("http://example.org/service"))
        assert (statement, RDF.type, DCT.RightsStatement) in graph
        assert values(graph, RDFS.label, statement) == [Literal("Only for approved researchers")]

    def test_a_plain_format_becomes_a_labelled_node(self):
        graph = serialize(self._distribution(format="CSV", mimetype="text/csv"))

        (fmt,) = values(graph, DCT["format"], URIRef("http://example.org/dist"))
        (media_type,) = values(graph, DCAT.mediaType, URIRef("http://example.org/dist"))
        assert (fmt, RDF.type, DCT.MediaTypeOrExtent) in graph
        assert values(graph, RDFS.label, fmt) == [Literal("CSV")]
        assert (media_type, RDF.type, DCT.MediaType) in graph
        assert values(graph, RDFS.label, media_type) == [Literal("text/csv")]

    def test_a_format_iri_stays_an_iri(self):
        iri = "http://publications.europa.eu/resource/authority/file-type/CSV"

        graph = serialize(self._distribution(format=iri))

        assert values(graph, DCT["format"], URIRef("http://example.org/dist")) == [URIRef(iri)]

    def test_the_health_dcat_ap_profile_still_writes_a_plain_format(self):
        graph = serialize(self._distribution(format="CSV"), EuropeanHealthDCATAPProfile)

        assert values(graph, DCT["format"], URIRef("http://example.org/dist")) == [Literal("CSV")]

    def test_the_documentation_of_a_data_service_is_parsed(self):
        ttl = AGENT_PREFIXES + """
        <http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
        <http://example.org/dist> a dcat:Distribution ; dcat:accessURL <http://example.org/file> ;
            dcat:accessService <http://example.org/service> .
        <http://example.org/service> a dcat:DataService ; dct:title "Service" ;
            foaf:page <https://example.org/docs> ; dcat:endpointURL <http://example.org/endpoint> .
        """

        (resource,) = parse(ttl)["resources"]

        (service,) = json.loads(resource["access_services"]) if isinstance(resource["access_services"], str) else resource["access_services"]
        assert service["documentation"] == ["https://example.org/docs"]

    def test_several_access_urls_give_a_warning(self, caplog):
        ttl = AGENT_PREFIXES + """
        <http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
        <http://example.org/dist> a dcat:Distribution ; dcat:accessURL <http://example.org/f1> , <http://example.org/f2> .
        """

        with caplog.at_level(logging.WARNING):
            parse(ttl)

        assert any("resources.access_url" in r.getMessage() for r in caplog.records)


class TestWhatTheSchemaHasNoSubfieldFor:
    """Subfields that the loaded schema does not define are dropped from agents and data services."""

    def test_the_contact_point_subfields_are_dropped_when_the_schema_lacks_them(self):
        narrow = {
            **SCHEMA,
            "dataset_fields": [
                _field("hdab", repeating_subfields=_agent_subfields()) if f["field_name"] == "hdab" else f
                for f in SCHEMA["dataset_fields"]
            ],
        }
        graph = Graph().parse(data=HDAB_TTL, format="turtle")
        with mock.patch.object(base, "get_action", lambda name: lambda ctx, data: narrow):
            (hdab,) = EuropeanHealthDCATAPR8Profile(graph).parse_dataset({"extras": []}, DATASET)["hdab"]

        assert hdab["email"] == ["hdab@example.org"]
        assert not set(CONTACT_POINT) & set(hdab)

    def test_the_subfields_are_kept_when_the_schema_has_them(self):
        (hdab,) = parse(HDAB_TTL)["hdab"]

        assert set(CONTACT_POINT) <= set(hdab)


SERVICE_WITH_CREATOR_TTL = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
<http://example.org/dist> a dcat:Distribution ; dcat:accessURL <http://example.org/file> ;
    dcat:accessService <http://example.org/service> .
<http://example.org/service> a dcat:DataService ; dct:title "Service" ;
    dcat:endpointURL <http://example.org/endpoint> ;
    dct:modified "2025-10-16T12:00:00Z"^^xsd:dateTime ;
    dct:creator <http://example.org/creator> .
<http://example.org/creator> a foaf:Agent ; foaf:name "Creator" ; foaf:mbox <mailto:creator@example.org> .
"""


def _the_access_service(dataset_dict):
    (resource,) = dataset_dict["resources"]
    services = resource["access_services"]
    (service,) = json.loads(services) if isinstance(services, str) else services
    return service


class TestAccessServiceStructuresTheSchemaHasNoSubfieldFor:
    """R8 has no dct:creator on a data service. CKAN refuses an unknown list of dicts as junk, so the whole dataset would fail."""

    def test_a_creator_of_a_data_service_is_dropped(self):
        service = _the_access_service(parse(SERVICE_WITH_CREATOR_TTL))

        assert "creator" not in service
        assert service["title"] == "Service"

    def test_the_drop_gives_a_warning(self, caplog):
        parse(SERVICE_WITH_CREATOR_TTL)

        assert any("creator" in r.getMessage() and "data service" in r.getMessage() for r in caplog.records)

    def test_a_schema_that_has_the_subfield_keeps_it(self):
        with_creator = {
            **SCHEMA,
            "resource_fields": [
                _field(
                    "access_services",
                    repeating_subfields=[_field("title"), _field("documentation"), _field("creator", repeating_subfields=_agent_subfields())],
                )
            ],
        }

        service = _the_access_service(parse(SERVICE_WITH_CREATOR_TTL, schema=with_creator))

        assert service["creator"]

    def test_plain_values_the_schema_has_no_subfield_for_are_left_alone(self):
        """CKAN keeps them as extras instead of refusing the dataset, so nothing is lost."""
        service = _the_access_service(parse(SERVICE_WITH_CREATOR_TTL))

        assert service["modified"] == "2025-10-16T12:00:00+00:00"


ACTIVITY_TTL = AGENT_PREFIXES + """
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<http://example.org/dataset> a dcat:Dataset ; prov:wasGeneratedBy <http://example.org/activity> .
<http://example.org/activity> a prov:Activity ; rdfs:label "Collection" ;
    prov:wasAssociatedWith <http://example.org/maker> .
<http://example.org/maker> a foaf:Agent ; foaf:name "Maker" ; foaf:mbox <mailto:maker@example.org> .
"""

ACTIVITY_SCHEMA = {
    **SCHEMA,
    "dataset_fields": [
        *SCHEMA["dataset_fields"],
        _field("was_generated_by", repeating_subfields=[_field("uri"), _field("label"), _field("type"), _field("dct_type")]),
    ],
}


class TestActivityStructuresTheSchemaHasNoSubfieldFor:
    """The R8 Activity has no prov:wasAssociatedWith. CKAN refuses the unknown list of agents as junk."""

    def test_the_agents_associated_with_an_activity_are_dropped(self):
        (activity,) = parse(ACTIVITY_TTL, schema=ACTIVITY_SCHEMA)["was_generated_by"]

        assert "wasAssociatedWith" not in activity
        assert activity["label"] == "Collection"

    def test_the_drop_gives_a_warning(self, caplog):
        parse(ACTIVITY_TTL, schema=ACTIVITY_SCHEMA)

        assert any("wasAssociatedWith" in r.getMessage() and "activity" in r.getMessage() for r in caplog.records)

    def test_a_schema_that_has_the_subfield_keeps_it(self):
        with_agents = {
            **ACTIVITY_SCHEMA,
            "dataset_fields": [
                _field(
                    "was_generated_by",
                    repeating_subfields=[_field("label"), _field("wasAssociatedWith", repeating_subfields=_agent_subfields())],
                )
                if f["field_name"] == "was_generated_by"
                else f
                for f in ACTIVITY_SCHEMA["dataset_fields"]
            ],
        }

        (activity,) = parse(ACTIVITY_TTL, schema=with_agents)["was_generated_by"]

        assert activity["wasAssociatedWith"]


HDEU = "https://hdeu-dcat.data.health.europa.eu/resource/authority"


class TestVocabularyIris:
    """R8 wants the health vocabularies under one host; a bare authority code gets its IRI."""

    @pytest.mark.parametrize(
        "key, predicate, vocabulary, code",
        [
            ("health_category", HEALTHDCATAP.healthCategory, "healthcategories", "EHRS"),
            ("health_theme", HEALTHDCATAP.healthTheme, "health-theme", "HEALTH_SYSTEMS"),
            ("coding_system", HEALTHDCATAP.hasCodingSystem, "coding-system", "SNOMED-CT"),
            ("conforms_to", DCT.conformsTo, "standard", "DICOM"),
        ],
    )
    def test_a_bare_code_becomes_the_iri_in_its_vocabulary(self, key, predicate, vocabulary, code):
        graph = serialize({key: [code]})

        assert values(graph, predicate) == [URIRef(f"{HDEU}/{vocabulary}/{code}")]

    @pytest.mark.parametrize("key, predicate", [("coding_system", HEALTHDCATAP.hasCodingSystem), ("conforms_to", DCT.conformsTo)])
    def test_an_expanded_standard_is_typed(self, key, predicate):
        graph = serialize({key: ["DICOM"]})

        (iri,) = values(graph, predicate)
        assert (iri, RDF.type, DCT.Standard) in graph

    @pytest.mark.parametrize(
        "key, predicate",
        [
            ("health_category", HEALTHDCATAP.healthCategory),
            ("health_theme", HEALTHDCATAP.healthTheme),
            ("coding_system", HEALTHDCATAP.hasCodingSystem),
        ],
    )
    def test_an_iri_is_left_alone_whatever_its_host(self, key, predicate):
        for iri in ("http://www.wikidata.org/entity/Q12136", f"{HDEU}/other/ABC", "http://purl.org/adms/x"):
            assert URIRef(iri) in values(serialize({key: [iri]}), predicate)

    @pytest.mark.parametrize("text", ["Electronic health records", "ehrs", "EHR records", "Cancer"])
    def test_a_value_that_is_not_shaped_like_a_code_is_left_alone(self, text):
        graph = serialize({"health_category": [text]})

        (node,) = values(graph, HEALTHDCATAP.healthCategory)
        assert not str(node).startswith(HDEU)
        assert values(graph, SKOS.prefLabel, node) == [Literal(text)]

    @pytest.mark.parametrize(
        "key, predicate, text",
        [
            ("conforms_to", DCT.conformsTo, "GDPR"),
            ("conforms_to", DCT.conformsTo, "1.0"),
            ("conforms_to", DCT.conformsTo, "2016"),
            ("health_category", HEALTHDCATAP.healthCategory, "DNA"),
            ("health_theme", HEALTHDCATAP.healthTheme, "COVID"),
            ("coding_system", HEALTHDCATAP.hasCodingSystem, "LOINC2"),
        ],
    )
    def test_a_value_shaped_like_a_code_but_not_in_the_vocabulary_stays_text(self, key, predicate, text):
        """The vocabularies are closed: an acronym or a version number is not turned into an invented IRI."""
        graph = serialize({key: [text]})

        (node,) = values(graph, predicate)
        assert isinstance(node, BNode)
        assert not str(node).startswith(HDEU)
        assert text in {str(o) for _, o in graph.predicate_objects(node)}

    @pytest.mark.parametrize(
        "key, predicate, text",
        [("coding_system", HEALTHDCATAP.hasCodingSystem, "LOINC2"), ("health_theme", HEALTHDCATAP.healthTheme, "COVID")],
    )
    def test_a_text_that_cannot_become_an_iri_is_reported(self, caplog, key, predicate, text):
        with caplog.at_level(logging.WARNING):
            serialize({key: [text]})

        assert any(text in r.getMessage() and "neither a code" in r.getMessage() for r in caplog.records)

    def test_a_code_and_an_iri_are_not_reported(self, caplog):
        with caplog.at_level(logging.WARNING):
            serialize({"coding_system": ["SNOMED-CT", "http://www.wikidata.org/entity/P1690"]})

        assert not [r for r in caplog.records if "neither a code" in r.getMessage()]

    @pytest.mark.parametrize("vocabulary", sorted(AUTHORITY_CODES))
    def test_every_code_of_a_vocabulary_is_an_iri(self, vocabulary):
        assert AUTHORITY_CODES[vocabulary]
        assert all(code and code == code.strip() for code in AUTHORITY_CODES[vocabulary])

    def test_a_publisher_type_that_is_not_in_the_vocabulary_stays_text(self):
        graph = serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "type": "college"}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, DCT.type, agent) == [Literal("college")]

    def test_a_health_activity_type_that_is_not_in_the_vocabulary_stays_text(self):
        graph = serialize({"was_generated_by": [{"uri": "http://example.org/act", "dct_type": "COVID"}]})

        assert values(graph, DCT.type, URIRef("http://example.org/act")) == [Literal("COVID")]

    @pytest.mark.parametrize("role", ["hdab", "custodian", "hdab_coordinator", "publisher"])
    def test_a_publisher_type_code_becomes_an_iri_on_every_agent(self, role):
        predicate = {
            "hdab": HEALTHDCATAP.hdab,
            "custodian": GEODCATAP.custodian,
            "hdab_coordinator": HEALTHDCATAP.hdabCoordinator,
            "publisher": DCT.publisher,
        }[role]

        graph = serialize({role: [{"uri": "http://example.org/a", "name": "A", "type": "non-gov-org"}]})

        (agent,) = values(graph, predicate)
        assert values(graph, DCT.type, agent) == [URIRef(f"{HDEU}/publisher-type/non-gov-org")]

    def test_a_publisher_type_iri_is_left_alone(self):
        iri = "http://purl.org/adms/publishertype/NonProfitOrganisation"

        graph = serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "type": iri}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, DCT.type, agent) == [URIRef(iri)]

    def test_a_health_activity_type_code_becomes_an_iri(self):
        graph = serialize({"was_generated_by": [{"uri": "http://example.org/act", "dct_type": "ROUTINE_RECORDS"}]})

        assert values(graph, DCT.type, URIRef("http://example.org/act")) == [
            URIRef(f"{HDEU}/health-activity/ROUTINE_RECORDS")
        ]

    def test_a_health_activity_type_iri_is_left_alone(self):
        iri = f"{HDEU}/health-activity/ROUTINE_RECORDS"

        graph = serialize({"was_generated_by": [{"uri": "http://example.org/act", "dct_type": iri}]})

        assert values(graph, DCT.type, URIRef("http://example.org/act")) == [URIRef(iri)]

    def test_the_health_dcat_ap_profile_does_not_expand_codes(self):
        graph = serialize({"health_category": ["EHRS"]}, EuropeanHealthDCATAPProfile)

        assert values(graph, HEALTHDCATAP.healthCategory) == [Literal("EHRS")]


CONTACT_TTL = PREFIXES + """
@prefix vcard: <http://www.w3.org/2006/vcard/ns#> .
<http://example.org/dataset> a dcat:Dataset ;
    dcat:contactPoint [ a vcard:Kind ; vcard:hasURL <https://example.org/support> ;
                        vcard:hasEmail <mailto:support@example.org> ] .
"""

# A schema that lists the urls of a contact keeps the list
LISTED_URLS_SCHEMA = {
    **SCHEMA,
    "dataset_fields": [
        _field("contact", repeating_subfields=[
            _field("email"),
            _field("url", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        ])
    ],
}


def contact_urls(graph):
    (contact,) = values(graph, DCAT.contactPoint)
    return values(graph, VCARD.hasURL, contact)


class TestContactPage:
    """vcard:Kind has at most one vcard:hasURL in R8 (Kind_Shape), the contact page."""

    def test_the_contact_page_is_parsed_as_one_value(self):
        (contact,) = parse(CONTACT_TTL)["contact"]

        assert contact["url"] == "https://example.org/support"
        assert contact["email"] == "support@example.org"

    def test_a_contact_without_a_page_has_an_empty_url(self):
        ttl = PREFIXES + """
        @prefix vcard: <http://www.w3.org/2006/vcard/ns#> .
        <http://example.org/dataset> a dcat:Dataset ;
            dcat:contactPoint [ a vcard:Kind ; vcard:hasEmail <mailto:support@example.org> ] .
        """

        (contact,) = parse(ttl)["contact"]

        assert not contact["url"]

    def test_a_schema_that_lists_the_urls_keeps_the_list(self):
        (contact,) = parse(CONTACT_TTL, schema=LISTED_URLS_SCHEMA)["contact"]

        assert contact["url"] == ["https://example.org/support"]

    def test_one_url_is_serialized_once(self):
        graph = serialize({"contact": [{"email": "a@example.org", "url": "https://example.org/a"}]})

        assert contact_urls(graph) == [URIRef("https://example.org/a")]

    def test_a_list_of_urls_is_written_as_the_first_one_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"contact": [{"email": "a@example.org", "url": ["https://example.org/a", "https://example.org/b"]}]})

        assert contact_urls(graph) == [URIRef("https://example.org/a")]
        assert any("only the first is kept" in record.getMessage() for record in caplog.records)

    def test_a_schema_that_lists_the_urls_writes_all_of_them(self):
        graph = serialize(
            {"contact": [{"email": "a@example.org", "url": ["https://example.org/a", "https://example.org/b"]}]},
            schema=LISTED_URLS_SCHEMA,
        )

        assert len(contact_urls(graph)) == 2

    def test_the_health_dcat_ap_profile_still_writes_every_url(self):
        graph = serialize(
            {"contact": [{"email": "a@example.org", "url": ["https://example.org/a", "https://example.org/b"]}]},
            EuropeanHealthDCATAPProfile,
        )

        assert len(contact_urls(graph)) == 2


POLICY_TTL = PREFIXES + """
@prefix odrl: <http://www.w3.org/ns/odrl/2/> .
<http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
<http://example.org/dist> a dcat:Distribution ;
    dcat:accessURL <http://example.org/access> ;
    %s .
"""
DIST = URIRef("http://example.org/dist")


def policies(graph):
    return values(graph, ODRL.hasPolicy, DIST)


class TestDistributionPolicy:
    """odrl:hasPolicy (0..1) of a Distribution, kept as the IRI of the policy."""

    def test_the_policy_iri_is_parsed_into_has_policy(self):
        (resource,) = parse(POLICY_TTL % "odrl:hasPolicy <http://example.org/policy>")["resources"]

        assert resource["has_policy"] == "http://example.org/policy"

    def test_a_distribution_without_a_policy_has_no_field(self):
        (resource,) = parse(POLICY_TTL % "dct:title \"d\"")["resources"]

        assert "has_policy" not in resource

    def test_a_blank_node_policy_is_dropped_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(POLICY_TTL % "odrl:hasPolicy [ a odrl:Policy ]")["resources"]

        assert "has_policy" not in resource
        assert any("blank node" in record.getMessage() for record in caplog.records)

    def test_several_policies_give_a_warning_and_the_first_iri(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(
                POLICY_TTL % "odrl:hasPolicy <http://example.org/policy-b>, <http://example.org/policy-a>"
            )["resources"]

        assert resource["has_policy"] == "http://example.org/policy-a"
        assert any("only the first is kept" in record.getMessage() for record in caplog.records)

    def test_the_policy_is_serialized_as_an_iri(self):
        graph = serialize({"resources": [{"id": "r1", "uri": str(DIST), "has_policy": "http://example.org/policy"}]})

        assert policies(graph) == [URIRef("http://example.org/policy")]
        assert {prefix: str(namespace) for prefix, namespace in graph.namespaces()}["odrl"] == str(ODRL)

    def test_a_value_that_is_not_an_iri_is_not_serialized(self, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"resources": [{"id": "r1", "uri": str(DIST), "has_policy": "free text"}]})

        assert policies(graph) == []
        assert any("is not an IRI" in record.getMessage() for record in caplog.records)

    def test_an_empty_policy_writes_nothing(self):
        graph = serialize({"resources": [{"id": "r1", "uri": str(DIST), "has_policy": ""}]})

        assert policies(graph) == []

    def test_the_parse_of_the_serialization_gives_the_policy_back(self):
        graph = serialize({"resources": [{"id": "r1", "uri": str(DIST), "has_policy": "http://example.org/policy"}]})
        graph.add((DATASET, RDF.type, DCAT.Dataset))
        graph.add((DATASET, DCAT.distribution, DIST))

        (resource,) = _profile(graph).parse_dataset({"extras": []}, DATASET)["resources"]

        assert resource["has_policy"] == "http://example.org/policy"

    def test_the_health_dcat_ap_profile_does_not_write_the_policy(self):
        graph = serialize(
            {"resources": [{"id": "r1", "uri": str(DIST), "has_policy": "http://example.org/policy"}]},
            EuropeanHealthDCATAPProfile,
        )

        assert policies(graph) == []


RETENTION_TTL = POLICY_TTL % """healthdcatap:retentionPeriod [ a dct:PeriodOfTime ;
        dcat:startDate "2020-01-01"^^xsd:date ; dcat:endDate "2030-01-01"^^xsd:date ]"""


class TestDistributionKeys:
    """What a distribution keeps after the parse is what R8 defines on it."""

    def test_the_retention_period_of_a_distribution_is_not_read(self):
        (resource,) = parse(RETENTION_TTL)["resources"]

        assert "retention_period" not in resource

    def test_the_health_dcat_ap_profile_still_reads_it(self):
        (resource,) = parse(RETENTION_TTL, EuropeanHealthDCATAPProfile)["resources"]

        assert resource["retention_period"]

    def test_the_link_to_the_distribution_node_is_kept_for_a_profile_chained_after_this_one(self):
        (resource,) = parse(POLICY_TTL % "dct:title \"d\"")["resources"]

        assert resource["distribution_ref"] == str(DIST)

    def test_the_policy_is_read_and_the_link_is_kept(self):
        (resource,) = parse(POLICY_TTL % "odrl:hasPolicy <http://example.org/policy>")["resources"]

        assert resource["has_policy"] == "http://example.org/policy"
        assert resource["distribution_ref"] == str(DIST)

    def test_a_retention_period_of_a_resource_is_not_serialized(self):
        resource = {"id": "r1", "uri": str(DIST), "retention_period": [{"start": "2020-01-01", "end": "2030-01-01"}]}

        graph = serialize({"resources": [resource]})

        assert values(graph, HEALTHDCATAP.retentionPeriod, DIST) == []

    def test_the_health_dcat_ap_profile_still_serializes_it(self):
        resource = {"id": "r1", "uri": str(DIST), "retention_period": [{"start": "2020-01-01", "end": "2030-01-01"}]}

        graph = serialize({"resources": [resource]}, EuropeanHealthDCATAPProfile)

        assert values(graph, HEALTHDCATAP.retentionPeriod, DIST)

    def test_the_retention_period_of_the_dataset_is_still_serialized(self):
        graph = serialize({"retention_period": [{"start": "2020-01-01", "end": "2030-01-01"}], "resources": []})

        assert values(graph, HEALTHDCATAP.retentionPeriod)


MANY_TTL = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hdab <http://example.org/hdab> .
<http://example.org/hdab> a foaf:Agent ; foaf:name "HDAB" ;
    cv:contactPoint [ a cv:ContactPoint ;
        cv:email "b@example.org", "a@example.org" ;
        cv:contactPage <https://example.org/page-b>, <https://example.org/page-a> ;
        cv:telephone "+32 2 555 0102", "+32 2 555 0101" ] .
"""


def single_valued_schema():
    """An agent whose schema declares its email, contact page and telephone as single values."""
    plain = [_field(n) for n in ("uri", "name", "name_translated", "email", "url", "type", "publisher_note", *CONTACT_POINT)]
    return {
        **SCHEMA,
        "dataset_fields": [
            _field(f["field_name"], repeating_subfields=plain) if f["field_name"] in ("publisher", "hdab") else f
            for f in SCHEMA["dataset_fields"]
        ],
    }


class TestContactPointCardinality:
    """cv:ContactPoint: cv:email, cv:contactPage and cv:telephone are 0..n (R8, Contact point)."""

    def test_every_email_page_and_telephone_is_read_in_a_fixed_order(self):
        (hdab,) = parse(MANY_TTL)["hdab"]

        assert hdab["email"] == ["a@example.org", "b@example.org"]
        assert hdab["url"] == ["https://example.org/page-a", "https://example.org/page-b"]
        assert hdab["telephone"] == ["+32 2 555 0101", "+32 2 555 0102"]

    def test_every_value_is_serialized_on_the_one_contact_point(self):
        agent = {
            "uri": "http://example.org/hdab",
            "name": "HDAB",
            "email": ["a@example.org", "b@example.org"],
            "url": ["https://example.org/page-a", "https://example.org/page-b"],
            "telephone": ["+32 2 555 0101", "+32 2 555 0102"],
        }

        graph = serialize({"hdab": [agent]})

        (contact_point,) = values(graph, CV.contactPoint, URIRef("http://example.org/hdab"))
        assert values(graph, CV.email, contact_point) == [Literal("a@example.org"), Literal("b@example.org")]
        assert values(graph, CV.contactPage, contact_point) == [
            URIRef("https://example.org/page-a"),
            URIRef("https://example.org/page-b"),
        ]
        assert len(values(graph, CV.telephone, contact_point)) == 2

    def test_a_single_value_is_serialized_as_before(self):
        agent = {"uri": "http://example.org/hdab", "name": "HDAB", "email": "a@example.org", "telephone": "123"}

        graph = serialize({"hdab": [agent]})

        (contact_point,) = values(graph, CV.contactPoint, URIRef("http://example.org/hdab"))
        assert values(graph, CV.email, contact_point) == [Literal("a@example.org")]
        assert values(graph, CV.telephone, contact_point) == [Literal("123")]

    def test_a_schema_that_holds_one_value_keeps_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (hdab,) = parse(MANY_TTL, schema=single_valued_schema())["hdab"]

        assert hdab["email"] == "a@example.org"
        assert hdab["url"] == "https://example.org/page-a"
        assert any("holds one" in record.getMessage() for record in caplog.records)

    def test_the_parse_of_the_serialization_gives_all_values_back(self):
        (hdab,) = parse(MANY_TTL)["hdab"]

        graph = serialize({"hdab": [hdab]})
        graph.add((DATASET, RDF.type, DCAT.Dataset))
        graph.add((DATASET, HEALTHDCATAP.hdab, URIRef(hdab["uri"])))
        (again,) = _profile(graph).parse_dataset({"extras": []}, DATASET)["hdab"]

        for key in ("email", "url", "telephone"):
            assert again[key] == hdab[key], key



RELATIONSHIP_TTL = PREFIXES + """
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<http://example.org/dataset> a dcat:Dataset ;
    dcat:qualifiedRelation <http://example.org/rel> .
<http://example.org/rel> a dcat:Relationship ;
    dct:relation <http://example.org/other-b>, <http://example.org/other-a> ;
    dcat:hadRole <http://example.org/role-b>, <http://example.org/role-a> .
"""


def single_relation_schema():
    """A relationship whose schema declares its relation and role as single values."""
    plain = [_field(n) for n in ("uri", "relation", "role")]
    return {
        **SCHEMA,
        "dataset_fields": [
            _field("qualified_relation", repeating_subfields=plain) if f["field_name"] == "qualified_relation" else f
            for f in SCHEMA["dataset_fields"]
        ],
    }


class TestQualifiedRelationCardinality:
    """dcat:Relationship: dct:relation and dcat:hadRole are 1..n (R8, Relationship)."""

    def test_every_relation_and_role_is_parsed_sorted(self):
        (relation,) = parse(RELATIONSHIP_TTL)["qualified_relation"]

        assert relation["uri"] == "http://example.org/rel"
        assert relation["relation"] == ["http://example.org/other-a", "http://example.org/other-b"]
        assert relation["role"] == ["http://example.org/role-a", "http://example.org/role-b"]

    def test_a_schema_that_holds_one_value_gets_one_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (relation,) = parse(RELATIONSHIP_TTL, schema=single_relation_schema())["qualified_relation"]

        assert isinstance(relation["relation"], str) and isinstance(relation["role"], str)
        messages = [record.getMessage() for record in caplog.records]
        assert any("qualified_relation.relation" in m for m in messages)
        assert any("qualified_relation.role" in m for m in messages)

    def test_a_list_valued_schema_does_not_warn(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(RELATIONSHIP_TTL)

        assert not [r for r in caplog.records if "qualified_relation" in r.getMessage()]

    def test_every_relation_and_role_is_written(self):
        graph = serialize(
            {
                "qualified_relation": [
                    {
                        "uri": "http://example.org/rel",
                        "relation": ["http://example.org/other-a", "a free text relation, with a comma"],
                        "role": ["http://example.org/role-a", "http://example.org/role-b"],
                    }
                ]
            }
        )
        rel = URIRef("http://example.org/rel")

        assert (DATASET, DCAT.qualifiedRelation, rel) in graph
        assert (rel, RDF.type, DCAT.Relationship) in graph
        assert [str(v) for v in values(graph, DCT.relation, rel)] == [
            "a free text relation, with a comma",
            "http://example.org/other-a",
        ]
        assert [str(v) for v in values(graph, DCAT.hadRole, rel)] == ["http://example.org/role-a", "http://example.org/role-b"]
        assert (URIRef("http://example.org/role-a"), RDF.type, DCAT.Role) in graph
        assert (URIRef("http://example.org/other-a"), RDF.type, RDFS.Resource) in graph

    def test_a_single_string_value_is_written_as_one_value(self):
        graph = serialize({"qualified_relation": [{"relation": "http://example.org/a, b", "role": "http://example.org/r"}]})
        (rel,) = graph.objects(DATASET, DCAT.qualifiedRelation)

        assert len(values(graph, DCT.relation, rel)) == 1
        assert len(values(graph, DCAT.hadRole, rel)) == 1

    def test_an_empty_relationship_is_not_written(self):
        graph = serialize({"qualified_relation": [{"uri": "", "relation": [], "role": []}]})

        assert not list(graph.objects(DATASET, DCAT.qualifiedRelation))

    def test_it_round_trips(self):
        (relation,) = parse(RELATIONSHIP_TTL)["qualified_relation"]
        again = parse(serialize({"qualified_relation": [relation]}).serialize(format="turtle"))["qualified_relation"]

        assert again == [relation]


ATTRIBUTION_TTL = PREFIXES + """
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<http://example.org/dataset> a dcat:Dataset ;
    prov:qualifiedAttribution [
        a prov:Attribution ;
        prov:agent <http://example.org/agent> ;
        dcat:hadRole <http://example.org/role-b>, <http://example.org/role-a>
    ] .
<http://example.org/agent> a foaf:Agent ; foaf:name "Agent"@en .
"""


def single_role_schema():
    plain = [_field("agent"), _field("role")]
    return {
        **SCHEMA,
        "dataset_fields": [
            _field("qualified_attribution", repeating_subfields=plain) if f["field_name"] == "qualified_attribution" else f
            for f in SCHEMA["dataset_fields"]
        ],
    }


class TestQualifiedAttributionRoles:
    """prov:Attribution: dcat:hadRole is 1..n."""

    def test_every_role_is_parsed_sorted(self):
        (attribution,) = parse(ATTRIBUTION_TTL)["qualified_attribution"]

        assert attribution["role"] == ["http://example.org/role-a", "http://example.org/role-b"]
        assert attribution["agent"][0]["uri"] == "http://example.org/agent"

    def test_a_schema_that_holds_one_role_gets_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (attribution,) = parse(ATTRIBUTION_TTL, schema=single_role_schema())["qualified_attribution"]

        assert attribution["role"] == "http://example.org/role-a"
        assert any("dcat:hadRole" in record.getMessage() for record in caplog.records)

    def test_every_role_and_the_agent_are_written(self):
        graph = serialize(
            {
                "qualified_attribution": [
                    {
                        "agent": [{"uri": "http://example.org/agent", "name": "Agent"}],
                        "role": ["http://example.org/role-a", "http://example.org/role-b"],
                    }
                ]
            }
        )
        (node,) = graph.objects(DATASET, PROV.qualifiedAttribution)

        assert (node, RDF.type, PROV.Attribution) in graph
        assert [str(v) for v in values(graph, DCAT.hadRole, node)] == ["http://example.org/role-a", "http://example.org/role-b"]
        assert (URIRef("http://example.org/role-a"), RDF.type, DCAT.Role) in graph
        assert (node, PROV.agent, URIRef("http://example.org/agent")) in graph

    def test_a_single_role_string_is_written_as_one_role(self):
        graph = serialize({"qualified_attribution": [{"agent": [], "role": "http://example.org/role-a"}]})
        (node,) = graph.objects(DATASET, PROV.qualifiedAttribution)

        assert len(values(graph, DCAT.hadRole, node)) == 1

    def test_an_empty_attribution_is_not_written(self):
        graph = serialize({"qualified_attribution": [{"agent": [], "role": []}]})

        assert not list(graph.objects(DATASET, PROV.qualifiedAttribution))

    def test_it_round_trips(self):
        (attribution,) = parse(ATTRIBUTION_TTL)["qualified_attribution"]
        again = parse(serialize({"qualified_attribution": [attribution]}).serialize(format="turtle"))["qualified_attribution"]

        assert [a["role"] for a in again] == [attribution["role"]]


class TestEveryValuePerLanguageIsKept:
    """Values in the same language are all kept: with dct:provenance 1..n none may be lost."""

    TTL = PREFIXES + """
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
    <http://example.org/dataset> a dcat:Dataset ;
        dct:provenance [ a dct:ProvenanceStatement ; rdfs:label "Second statement"@en ] ,
                       [ a dct:ProvenanceStatement ; rdfs:label "First statement"@en ] ,
                       [ a dct:ProvenanceStatement ; rdfs:label "Eerste verklaring"@nl ] .
    """

    def test_statements_in_one_language_are_all_kept_sorted(self, caplog):
        with caplog.at_level(logging.WARNING):
            provenance = _multilingual(self.TTL, DCT.provenance)

        assert provenance == {"en": "First statement\n\nSecond statement", "nl": "Eerste verklaring"}
        assert any("they are joined" in record.getMessage() for record in caplog.records)

    @pytest.mark.parametrize("predicate", [DCT.title, DCT.description])
    def test_other_properties_keep_the_first_value_by_sort_order_and_report_the_others(self, caplog, predicate):
        ttl = PREFIXES + f"""
        <http://example.org/dataset> a dcat:Dataset ; <{predicate}> "B second"@en , "A first"@en .
        """
        with caplog.at_level(logging.WARNING):
            texts = _multilingual(ttl, predicate)

        assert texts == {"en": "A first", "nl": ""}
        messages = [record.getMessage() for record in caplog.records]
        assert any("only the first is kept" in m and "'A first'" in m and "'B second'" in m for m in messages)
        assert not any("they are joined" in m for m in messages)

    def test_a_title_in_two_values_does_not_come_back_as_a_new_joined_value(self):
        ttl = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:title "B second"@en , "A first"@en .'
        schema = {**SCHEMA, "dataset_fields": [*SCHEMA["dataset_fields"], _field("title_translated", validators="fluent_text")]}
        parsed = parse(ttl, schema=schema)

        again = serialize({"title_translated": parsed["title_translated"]}, schema=schema)

        assert [t for t in values(again, DCT.title) if str(t)] == [Literal("A first", lang="en")]

    def test_one_value_per_language_is_unchanged_and_missing_form_languages_are_empty(self):
        ttl = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:title "Title"@en .'

        assert _multilingual(ttl, DCT.title) == {"en": "Title", "nl": ""}

    def test_a_value_without_a_language_is_in_the_default_language(self):
        ttl = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; dct:title "Plain" .'

        assert _multilingual(ttl, DCT.title)["en"] == "Plain"


def _multilingual(turtle, predicate):
    graph = Graph().parse(data=turtle, format="turtle")
    return _profile(graph)._object_value_multilingual(DATASET, predicate)


def listed_schema():
    """A schema that declares the landing page and the type of a dataset as multiple values gives lists."""
    return {
        **SCHEMA,
        "dataset_fields": [*SCHEMA["dataset_fields"], _field("url", **LISTED), _field("dcat_type", **LISTED)],
    }


LANDING_AND_TYPES_TTL = PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ;
    dcat:landingPage <http://example.org/p2>, <http://example.org/p1> ;
    dct:type <http://example.org/t2>, <http://example.org/t1> .
"""


class TestLandingPageAndTypeAreLists:
    """dcat:landingPage and dct:type are 0..* in R8."""

    def test_every_landing_page_and_type_is_parsed_sorted(self, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(LANDING_AND_TYPES_TTL, schema=listed_schema())

        assert dataset["url"] == ["http://example.org/p1", "http://example.org/p2"]
        assert dataset["dcat_type"] == ["http://example.org/t1", "http://example.org/t2"]
        assert not [r for r in caplog.records if "only the first is kept" in r.getMessage()]

    def test_a_schema_that_holds_one_value_keeps_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(LANDING_AND_TYPES_TTL)

        assert isinstance(dataset["url"], str) and isinstance(dataset.get("dcat_type", ""), str)
        assert any("dcat_type" in r.getMessage() for r in caplog.records)
        assert any("landingPage" in r.getMessage() for r in caplog.records)

    def test_nothing_is_added_when_there_is_none(self):
        dataset = parse(PREFIXES + "<http://example.org/dataset> a dcat:Dataset .", schema=listed_schema())

        assert "url" not in dataset and "dcat_type" not in dataset

    def test_every_landing_page_and_type_is_written(self):
        graph = serialize(
            {"url": ["http://example.org/p1", "http://example.org/p2"], "dcat_type": ["http://example.org/t1", "a free type"]},
            schema=listed_schema(),
        )

        assert [str(v) for v in values(graph, DCAT.landingPage)] == ["http://example.org/p1", "http://example.org/p2"]
        assert (URIRef("http://example.org/p1"), RDF.type, FOAF.Document) in graph
        assert [str(v) for v in values(graph, DCT.type)] == ["a free type", "http://example.org/t1"]

    def test_a_single_string_is_written_as_one_value(self):
        graph = serialize({"url": "http://example.org/p1", "dcat_type": "http://example.org/t1"}, schema=listed_schema())

        assert len(values(graph, DCAT.landingPage)) == 1
        assert len(values(graph, DCT.type)) == 1

    def test_a_schema_that_holds_one_value_still_writes_it(self):
        graph = serialize({"url": "http://example.org/p1", "dcat_type": "http://example.org/t1"})

        assert [str(v) for v in values(graph, DCAT.landingPage)] == ["http://example.org/p1"]
        assert [str(v) for v in values(graph, DCT.type)] == ["http://example.org/t1"]

    def test_it_round_trips(self):
        dataset = parse(LANDING_AND_TYPES_TTL, schema=listed_schema())
        again = parse(serialize(dataset, schema=listed_schema()).serialize(format="turtle"), schema=listed_schema())

        assert (again["url"], again["dcat_type"]) == (dataset["url"], dataset["dcat_type"])


HOURS_TTL = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hdab <http://example.org/hdab> .
<http://example.org/hdab> a foaf:Agent ; foaf:name "HDAB"@en ;
    cv:contactPoint [
        a cv:ContactPoint ; cv:email "hdab@example.org" ;
        cv:openingHours [
            a time:TemporalEntity ;
            dct:description "Weekdays 08:30-16:30"@en, "Werkdagen 08:30-16:30"@nl ;
            cv:frequency <http://publications.europa.eu/resource/authority/frequency/WEEKLY>,
                         <http://publications.europa.eu/resource/authority/frequency/DAILY>
        ]
    ] .
"""


def single_frequency_schema():
    """Opening hours whose frequency holds one value."""
    hours = _field("opening_hours", repeating_subfields=[_field("description_translated"), _field("frequency")])
    plain = [hours if f["field_name"] == "opening_hours" else f for f in _agent_subfields(*CONTACT_POINT)]
    return {
        **SCHEMA,
        "dataset_fields": [
            _field(f["field_name"], repeating_subfields=plain) if f["field_name"] in ("hdab", "publisher") else f
            for f in SCHEMA["dataset_fields"]
        ],
    }


class TestOpeningHours:
    """time:TemporalEntity: dct:description in every language and one or more cv:frequency."""

    DAILY = "http://publications.europa.eu/resource/authority/frequency/DAILY"
    WEEKLY = "http://publications.europa.eu/resource/authority/frequency/WEEKLY"

    def test_the_description_is_kept_in_every_language_and_every_frequency_is_read_sorted(self):
        (hdab,) = parse(HOURS_TTL)["hdab"]

        assert hdab["opening_hours"] == [
            {
                "description_translated": {"en": "Weekdays 08:30-16:30", "nl": "Werkdagen 08:30-16:30"},
                "frequency": [self.DAILY, self.WEEKLY],
            }
        ]

    def test_a_schema_that_holds_one_frequency_gets_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (hdab,) = parse(HOURS_TTL, schema=single_frequency_schema())["hdab"]

        assert hdab["opening_hours"][0]["frequency"] == self.DAILY
        assert any("cv:frequency" in record.getMessage() for record in caplog.records)

    def test_every_description_and_frequency_is_written(self):
        graph = serialize(
            {
                "hdab": [
                    {
                        "name": "HDAB",
                        "email": ["hdab@example.org"],
                        "opening_hours": [
                            {
                                "description_translated": {"en": "Weekdays", "nl": "Werkdagen", "fr": ""},
                                "frequency": [self.DAILY, self.WEEKLY],
                            }
                        ],
                    }
                ]
            }
        )
        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        (hours,) = values(graph, CV.openingHours, contact_point)

        assert values(graph, DCT.description, hours) == [Literal("Weekdays", lang="en"), Literal("Werkdagen", lang="nl")]
        assert [str(v) for v in values(graph, CV.frequency, hours)] == [self.DAILY, self.WEEKLY]
        assert (URIRef(self.WEEKLY), RDF.type, DCT.Frequency) in graph

    def test_a_single_frequency_string_is_written_as_one_frequency(self):
        graph = serialize({"hdab": [{"name": "HDAB", "email": ["a@example.org"], "special_opening_hours": [{"frequency": self.DAILY}]}]})
        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        (special,) = values(graph, CV.specialOpeningHoursSpecification, contact_point)

        assert [str(v) for v in values(graph, CV.frequency, special)] == [self.DAILY]

    def test_it_round_trips(self):
        (hdab,) = parse(HOURS_TTL)["hdab"]
        graph = serialize({"hdab": [hdab]})
        again = _profile(graph).parse_dataset({"extras": []}, DATASET)

        assert again["hdab"][0]["opening_hours"] == hdab["opening_hours"]


DISTRIBUTION_LISTS_TTL = PREFIXES + """
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
<http://example.org/dist> a dcat:Distribution ;
    dcat:accessURL <http://example.org/access-b>, <http://example.org/access-a> ;
    dcat:downloadURL <http://example.org/file-b>, <http://example.org/file-a> ;
    dct:rights <http://example.org/rights-iri>,
        [ a dct:RightsStatement ; rdfs:label "Approved researchers only"@en, "Alleen goedgekeurde onderzoekers"@nl ],
        [ a dct:RightsStatement ; rdfs:label "No re-identification"@en ] .
<http://example.org/rights-iri> a dct:RightsStatement ; rdfs:label "Licensed use"@en .
"""


def distribution_lists_schema():
    """A schema that declares the access and download URL of a distribution as multiple values gives lists; the rights are a list of statements."""
    return {
        **SCHEMA,
        "resource_fields": [
            *SCHEMA["resource_fields"],
            _field("access_url", **LISTED),
            _field("download_url", **LISTED),
            _field("rights", repeating_subfields=[_field("uri"), _field("label_translated")]),
        ],
    }


class TestDistributionUrlsAndRightsAreLists:
    """dcat:accessURL (1..*), dcat:downloadURL (0..*) and dct:rights (0..*) of a Distribution in R8."""

    def test_every_access_and_download_url_is_parsed_sorted(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(DISTRIBUTION_LISTS_TTL, schema=distribution_lists_schema())["resources"]

        assert resource["access_url"] == ["http://example.org/access-a", "http://example.org/access-b"]
        assert resource["download_url"] == ["http://example.org/file-a", "http://example.org/file-b"]
        assert not [r for r in caplog.records if "only the first is kept" in r.getMessage()]

    def test_every_rights_statement_is_kept_with_its_iri_and_its_languages(self):
        (resource,) = parse(DISTRIBUTION_LISTS_TTL, schema=distribution_lists_schema())["resources"]

        statements = resource["rights"]
        assert len(statements) == 3
        assert {"label_translated": {"en": "No re-identification"}} in statements
        assert {"uri": "http://example.org/rights-iri", "label_translated": {"en": "Licensed use"}} in statements
        assert {
            "label_translated": {"en": "Approved researchers only", "nl": "Alleen goedgekeurde onderzoekers"}
        } in statements

    def test_a_distribution_without_them_gets_no_field(self):
        ttl = POLICY_TTL % 'dct:title "d"'
        schema = distribution_lists_schema()
        (resource,) = parse(ttl.replace("dcat:accessURL <http://example.org/access> ;", ""), schema=schema)["resources"]

        assert not {"access_url", "download_url", "rights"} & set(resource)

    def test_a_schema_that_holds_one_value_keeps_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(DISTRIBUTION_LISTS_TTL)["resources"]

        assert isinstance(resource["access_url"], str)
        assert any("resources.access_url" in r.getMessage() for r in caplog.records)
        assert any("resources.download_url" in r.getMessage() for r in caplog.records)

    def test_every_value_is_written(self):
        resource = {
            "id": "r1",
            "uri": str(DIST),
            "access_url": ["http://example.org/access-a", "http://example.org/access-b"],
            "download_url": ["http://example.org/file-a", "http://example.org/file-b"],
            "rights": [
                {"uri": "http://example.org/rights-iri", "label_translated": {"en": "Licensed use"}},
                {"label_translated": {"en": "Approved researchers only", "nl": "Alleen goedgekeurde onderzoekers"}},
            ],
        }
        graph = serialize({"resources": [resource]}, schema=distribution_lists_schema())

        assert [str(v) for v in values(graph, DCAT.accessURL, DIST)] == [
            "http://example.org/access-a",
            "http://example.org/access-b",
        ]
        assert [str(v) for v in values(graph, DCAT.downloadURL, DIST)] == [
            "http://example.org/file-a",
            "http://example.org/file-b",
        ]
        rights = values(graph, DCT.rights, DIST)
        assert len(rights) == 2
        assert all((node, RDF.type, DCT.RightsStatement) in graph for node in rights)
        labels = {str(label) for node in rights for label in graph.objects(node, RDFS.label)}
        assert labels == {"Licensed use", "Approved researchers only", "Alleen goedgekeurde onderzoekers"}
        assert (URIRef("http://example.org/rights-iri"), RDFS.label, Literal("Licensed use", lang="en")) in graph

    def test_a_single_string_is_written_as_one_value(self):
        resource = {"id": "r1", "uri": str(DIST), "access_url": "http://example.org/access-a"}
        graph = serialize({"resources": [resource]}, schema=distribution_lists_schema())

        assert [str(v) for v in values(graph, DCAT.accessURL, DIST)] == ["http://example.org/access-a"]

    def test_a_schema_that_holds_one_value_still_writes_it(self):
        resource = {"id": "r1", "uri": str(DIST), "access_url": "http://example.org/access-a", "rights": "Some rights"}
        graph = serialize({"resources": [resource]})

        assert [str(v) for v in values(graph, DCAT.accessURL, DIST)] == ["http://example.org/access-a"]
        (statement,) = values(graph, DCT.rights, DIST)
        assert str(next(graph.objects(statement, RDFS.label))) == "Some rights"

    def test_it_round_trips(self):
        schema = distribution_lists_schema()
        dataset = parse(DISTRIBUTION_LISTS_TTL, schema=schema)
        again = parse(serialize(dataset, schema=schema).serialize(format="turtle"), schema=schema)

        keys = ("access_url", "download_url")
        assert {k: again["resources"][0][k] for k in keys} == {k: dataset["resources"][0][k] for k in keys}

        def sort(statements):
            return sorted(statements, key=lambda s: json.dumps(s, sort_keys=True))

        assert sort(again["resources"][0]["rights"]) == sort(dataset["resources"][0]["rights"])


SPDX = Namespace("http://spdx.org/rdf/terms#")
SHA256 = URIRef("http://spdx.org/rdf/terms#checksumAlgorithm_sha256")

CHECKSUM_TTL = POLICY_TTL % """dcat:byteSize "10"^^xsd:nonNegativeInteger ;
    spdx:checksum [ a spdx:Checksum ; spdx:algorithm spdx:checksumAlgorithm_sha256 ; spdx:checksumValue "ABC123"^^xsd:hexBinary ]"""
CHECKSUM_TTL = CHECKSUM_TTL.replace("@prefix odrl", "@prefix spdx: <http://spdx.org/rdf/terms#> .\n@prefix odrl", 1)


def checksum_schema():
    """With a checksum entity in the schema, the checksum of a distribution is an entity with an algorithm and a value."""
    return {
        **SCHEMA,
        "resource_fields": [
            *SCHEMA["resource_fields"],
            _field(
                "checksum",
                repeating_once=True,
                repeating_subfields=[_field("algorithm"), _field("checksum_value")],
            ),
        ],
    }


class TestChecksumEntity:
    """spdx:Checksum (0..1) of a Distribution: an algorithm (1) and a checksum value (1, lower case xsd:hexBinary)."""

    def test_the_checksum_is_parsed_into_the_entity_with_a_lower_case_value(self):
        (resource,) = parse(CHECKSUM_TTL, schema=checksum_schema())["resources"]

        assert resource["checksum"] == [{"algorithm": str(SHA256), "checksum_value": "abc123"}]
        assert "hash" not in resource and "hash_algorithm" not in resource

    def test_a_schema_with_the_plain_fields_keeps_them(self):
        (resource,) = parse(CHECKSUM_TTL)["resources"]

        assert resource["hash_algorithm"] == str(SHA256)
        assert "checksum" not in resource

    def test_a_distribution_without_a_checksum_has_no_field(self):
        (resource,) = parse(POLICY_TTL % 'dct:title "d"', schema=checksum_schema())["resources"]

        assert not {"checksum", "hash", "hash_algorithm"} & set(resource)

    def test_a_value_that_is_not_hexadecimal_is_kept_with_a_warning(self, caplog):
        ttl = CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', '"not hex"')
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(ttl, schema=checksum_schema())["resources"]

        assert resource["checksum"] == [{"algorithm": str(SHA256), "checksum_value": "not hex"}]
        assert any("not hexadecimal" in record.getMessage() for record in caplog.records)

    def test_the_entity_is_written_as_an_spdx_checksum_with_a_lower_case_hex_binary(self):
        resource = {
            "id": "r1",
            "uri": str(DIST),
            "checksum": [{"algorithm": str(SHA256), "checksum_value": "ABC123"}],
        }
        graph = serialize({"resources": [resource]}, schema=checksum_schema())

        (checksum,) = values(graph, SPDX.checksum, DIST)
        assert (checksum, RDF.type, SPDX.Checksum) in graph
        assert list(graph.objects(checksum, SPDX.algorithm)) == [SHA256]
        assert list(graph.objects(checksum, SPDX.checksumValue)) == [Literal("abc123", datatype=XSD.hexBinary)]

    def test_a_value_that_is_not_hexadecimal_is_not_written(self, caplog):
        resource = {"id": "r1", "uri": str(DIST), "checksum": [{"algorithm": str(SHA256), "checksum_value": "zz"}]}
        with caplog.at_level(logging.WARNING):
            graph = serialize({"resources": [resource]}, schema=checksum_schema())

        assert values(graph, SPDX.checksum, DIST) == []
        assert any("not hexadecimal" in record.getMessage() for record in caplog.records)

    def test_it_round_trips(self):
        schema = checksum_schema()
        dataset = parse(CHECKSUM_TTL, schema=schema)
        again = parse(serialize(dataset, schema=schema).serialize(format="turtle"), schema=schema)

        assert again["resources"][0]["checksum"] == dataset["resources"][0]["checksum"]


SERVICE_TTL = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; dcat:distribution <http://example.org/dist> .
<http://example.org/dist> a dcat:Distribution ; dcat:accessURL <http://example.org/file> ;
    dcat:accessService <http://example.org/service> .
<http://example.org/service> a dcat:DataService ;
    dct:title "Query API"@en, "Bevragings-API"@nl ;
    dct:description "Queries the cohort"@en, "Bevraagt het cohort"@nl ;
    dcat:endpointDescription "How to call the endpoint"@en, <http://example.org/openapi.json> ;
    dcat:endpointURL <http://example.org/endpoint> .
"""


def multilingual_service_schema():
    """A schema that declares the title, description and endpoint description of a data service as language maps gets a text per language."""
    fluent = {"preset": "fluent_text"}
    service = [_field("title", **fluent), _field("description", **fluent), _field("endpoint_description", **fluent)]
    return {**SCHEMA, "resource_fields": [_field("access_services", repeating_subfields=service)]}


def services_of(resource):
    services = resource["access_services"]
    return json.loads(services) if isinstance(services, str) else services


class TestDataServiceTextsPerLanguage:
    """dct:title (1..*), dct:description and dcat:endpointDescription (0..*) of a Data Service."""

    def test_every_language_is_parsed(self):
        (resource,) = parse(SERVICE_TTL, schema=multilingual_service_schema())["resources"]

        (service,) = services_of(resource)
        assert service["title"] == {"en": "Query API", "nl": "Bevragings-API"}
        assert service["description"] == {"en": "Queries the cohort", "nl": "Bevraagt het cohort"}
        # a text and an IRI without a language are both kept, in the default language
        assert service["endpoint_description"] == {"en": "How to call the endpoint\n\nhttp://example.org/openapi.json"}

    def test_a_service_without_them_has_no_such_keys(self):
        ttl = SERVICE_TTL.replace('dct:title "Query API"@en, "Bevragings-API"@nl ;', "")
        (resource,) = parse(ttl, schema=multilingual_service_schema())["resources"]

        (service,) = services_of(resource)
        assert "title" not in service

    def test_a_schema_with_single_texts_keeps_the_first_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(SERVICE_TTL)["resources"]

        (service,) = services_of(resource)
        assert isinstance(service["title"], str)
        assert any("access_services.title" in r.getMessage() for r in caplog.records)

    def test_no_warning_when_the_texts_are_kept_per_language(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(SERVICE_TTL, schema=multilingual_service_schema())

        assert not [r for r in caplog.records if "only the first is kept" in r.getMessage()]

    def _written(self, service):
        resource = {"id": "r1", "uri": "http://example.org/dist", "access_services": [{"uri": "http://example.org/service", **service}]}
        return serialize({"resources": [resource]}, schema=multilingual_service_schema())

    def test_every_language_is_written_and_an_empty_one_is_not(self):
        graph = self._written(
            {"title": {"en": "Query API", "nl": "Bevragings-API", "de": ""}, "description": {"en": "Queries", "nl": ""}}
        )
        service = URIRef("http://example.org/service")

        assert values(graph, DCT.title, service) == [Literal("Bevragings-API", lang="nl"), Literal("Query API", lang="en")]
        assert values(graph, DCT.description, service) == [Literal("Queries", lang="en")]

    def test_an_endpoint_description_that_is_an_iri_stays_an_iri(self):
        graph = self._written({"endpoint_description": {"en": "http://example.org/openapi.json"}})

        assert values(graph, DCAT.endpointDescription, URIRef("http://example.org/service")) == [
            URIRef("http://example.org/openapi.json")
        ]

    def test_a_text_endpoint_description_keeps_its_language(self):
        graph = self._written({"endpoint_description": {"en": "How to call it", "nl": "Zo roep je het aan"}})

        assert values(graph, DCAT.endpointDescription, URIRef("http://example.org/service")) == [
            Literal("How to call it", lang="en"),
            Literal("Zo roep je het aan", lang="nl"),
        ]

    def test_it_round_trips(self):
        schema = multilingual_service_schema()
        (resource,) = parse(SERVICE_TTL, schema=schema)["resources"]
        dataset = {"resources": [{"id": "r1", "uri": "http://example.org/dist", "access_services": services_of(resource)}]}
        again = parse(serialize(dataset, schema=schema).serialize(format="turtle"), schema=schema)

        (service,) = services_of(again["resources"][0])
        assert service["title"] == {"en": "Query API", "nl": "Bevragings-API"}
        assert service["description"] == {"en": "Queries the cohort", "nl": "Bevraagt het cohort"}


class TestTheFirstValueIsStable:
    """Where the loaded schema holds one value, the first by text is kept: not the first of the graph."""

    @pytest.mark.parametrize("order", ['"b", "a"', '"a", "b"'])
    def test_the_same_identifier_is_kept_whatever_the_order_of_the_source(self, order, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(PREFIXES + f"<http://example.org/dataset> a dcat:Dataset ; dct:identifier {order} .")

        assert dataset["identifier"] == "a"
        message = next(r.getMessage() for r in caplog.records if "identifier" in r.getMessage())
        assert "'a'" in message and "'b'" in message

    @pytest.mark.parametrize("order", ["<http://example.org/p2>, <http://example.org/p1>", "<http://example.org/p1>, <http://example.org/p2>"])
    def test_the_same_landing_page_is_kept(self, order):
        dataset = parse(PREFIXES + f"<http://example.org/dataset> a dcat:Dataset ; dcat:landingPage {order} .")

        assert dataset["url"] == "http://example.org/p1"

    @pytest.mark.parametrize("order", ["<http://example.org/b>, <http://example.org/a>", "<http://example.org/a>, <http://example.org/b>"])
    def test_the_same_access_url_of_a_distribution_is_kept(self, order):
        (resource,) = parse(POLICY_TTL % f"dcat:accessURL {order}")["resources"]

        assert resource["access_url"] == "http://example.org/a"

    @pytest.mark.parametrize("order", ['"b", "a"', '"a", "b"'])
    def test_the_same_contact_point_is_read(self, order):
        points = " , ".join(f'[ cv:email {email} ]' for email in order.split(", "))
        dataset = parse(
            AGENT_PREFIXES
            + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hdab <http://example.org/a> . '
            f'<http://example.org/a> a foaf:Agent ; foaf:name "A" ; cv:contactPoint {points} .'
        )

        assert dataset["hdab"][0]["email"] == ["a"]

    def test_the_same_contact_page_of_a_table_is_read(self):
        graph = Graph().parse(
            data=PREFIXES
            + '@prefix csvw: <http://www.w3.org/ns/csvw#> . <http://example.org/dataset> healthdcatap:hasVariables [ csvw:table '
            '[ csvw:url <http://example.org/t2> , <http://example.org/t1> ] ] .',
            format="turtle",
        )

        (group,) = _profile(graph).parse_dataset({"extras": []}, DATASET)["variables"]

        assert group["tables"][0]["url"] == "http://example.org/t1"


class TestSeveralAgentsWhereR8AllowsOne:
    CUSTODIANS = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; geodcatap:custodian <http://example.org/c1> , <http://example.org/c2> .
<http://example.org/c1> a foaf:Agent ; foaf:name "C1" .
<http://example.org/c2> a foaf:Agent ; foaf:name "C2" .
"""

    def test_parsing_says_that_only_the_first_is_written(self, caplog):
        with caplog.at_level(logging.WARNING):
            assert len(parse(self.CUSTODIANS)["custodian"]) == 2

        assert any("2 custodian agents" in r.getMessage() for r in caplog.records)

    def test_writing_says_which_are_dropped(self, caplog):
        agents = [{"uri": "http://example.org/c1", "name": "C1"}, {"uri": "http://example.org/c2", "name": "C2"}]
        with caplog.at_level(logging.WARNING):
            graph = serialize({"custodian": agents})

        assert values(graph, GEODCATAP.custodian) == [URIRef("http://example.org/c1")]
        assert any("2 custodian agents" in r.getMessage() and "only the first is written" in r.getMessage() for r in caplog.records)

    def test_one_agent_gives_no_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            serialize({"custodian": [{"uri": "http://example.org/c1", "name": "C1"}]})

        assert not caplog.records


class TestHasStructuredDataText:
    TTL = PREFIXES + '<http://example.org/dataset> a dcat:Dataset ; healthdcatap:hasStructuredData "%s" .'

    @pytest.mark.parametrize("text, expected", [("true", True), ("1", True), ("false", False), ("0", False), (" TRUE ", True)])
    def test_a_boolean_is_read(self, text, expected):
        assert parse(self.TTL % text)["has_structured_data"] is expected

    @pytest.mark.parametrize("text", ["yes", "maybe"])
    def test_a_value_that_is_not_a_boolean_is_not_read_and_says_so(self, text, caplog):
        with caplog.at_level(logging.WARNING):
            dataset = parse(self.TTL % text)

        assert "has_structured_data" not in dataset
        assert any("not a boolean" in r.getMessage() and text in r.getMessage() for r in caplog.records)

    @pytest.mark.parametrize("value, expected", [(True, "true"), ("true", "true"), ("0", "false"), (False, "false")])
    def test_a_boolean_is_written(self, value, expected):
        graph = serialize({"has_structured_data": value})

        (written,) = values(graph, HEALTHDCATAP.hasStructuredData)
        assert str(written) == expected and written.datatype == XSD.boolean

    @pytest.mark.parametrize("value", ["yes", "unknown"])
    def test_a_value_that_is_not_a_boolean_is_not_written_as_false(self, value, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"has_structured_data": value})

        assert values(graph, HEALTHDCATAP.hasStructuredData) == []
        assert any("not a boolean" in r.getMessage() for r in caplog.records)


class TestTrustedDataHolderIsNotWritten:
    def test_a_dataset_that_carries_it_does_not_export_it(self):
        graph = serialize({"trusted_data_holder": True})

        assert values(graph, HEALTHDCATAP.trustedDataHolder) == []

    def test_the_health_dcat_ap_profile_still_writes_it(self):
        graph = serialize({"trusted_data_holder": True}, EuropeanHealthDCATAPProfile)

        assert values(graph, HEALTHDCATAP.trustedDataHolder) == [Literal(True)]


class TestIrisFromCkanValuesAreCleaned:
    SCHEMA_WITH_LISTS = {
        **SCHEMA,
        "resource_fields": [
            *SCHEMA["resource_fields"],
            _field("access_url", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
            _field("download_url", preset="multiple_text", validators="ignore_missing scheming_multiple_text"),
        ],
    }

    def test_an_access_url_with_a_space_is_written_once_and_encoded(self):
        resource = {"id": "r1", "uri": str(DIST), "access_url": ["https://example.org/a b"]}

        graph = serialize({"resources": [resource]}, schema=self.SCHEMA_WITH_LISTS)

        assert values(graph, DCAT.accessURL, DIST) == [URIRef("https://example.org/a%20b")]

    def test_the_second_download_url_is_encoded_too(self):
        resource = {"id": "r1", "uri": str(DIST), "download_url": ["https://example.org/a", "https://example.org/b c"]}

        graph = serialize({"resources": [resource]}, schema=self.SCHEMA_WITH_LISTS)

        assert values(graph, DCAT.downloadURL, DIST) == [URIRef("https://example.org/a"), URIRef("https://example.org/b%20c")]

    def test_a_contact_page_with_a_space_is_encoded(self):
        graph = serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "url": ["https://example.org/a b"]}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        assert values(graph, CV.contactPage, contact_point) == [URIRef("https://example.org/a%20b")]

    def test_the_graph_with_such_values_can_be_serialized(self):
        resource = {"id": "r1", "uri": str(DIST), "access_url": ["https://example.org/a b"]}

        graph = serialize({"resources": [resource]}, schema=self.SCHEMA_WITH_LISTS)

        assert "a b" not in graph.serialize(format="turtle")


class TestChecksumValues:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("ABC123", "abc123"),
            (" ab12 ", "ab12"),
            ("sha256:AB12", "ab12"),
            ("AB:12:cd", "ab12cd"),
            ("ab 12", "ab12"),
        ],
    )
    def test_a_notation_is_normalised_without_losing_the_value(self, text, expected):
        assert EuropeanHealthDCATAPR8Profile._normalise_checksum(text) == expected

    @pytest.mark.parametrize("text", ["abc", "zz", "not hex", "c2hhMjU2", "ab:cdef01", "sha256:abc"])
    def test_a_value_that_is_not_hexadecimal_is_not_normalised(self, text):
        assert EuropeanHealthDCATAPR8Profile._normalise_checksum(text) is None

    @pytest.mark.parametrize("text", ["sha256:AB12", "AB:12"])
    def test_a_prefixed_or_colon_separated_value_is_kept_on_parse(self, text):
        ttl = CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', f'"{text}"')

        (resource,) = parse(ttl, schema=checksum_schema())["resources"]

        assert resource["checksum"][0]["checksum_value"] == EuropeanHealthDCATAPR8Profile._normalise_checksum(text)

    def _without_algorithm(self, text):
        ttl = CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', f'"{text}"')
        return ttl.replace("spdx:algorithm spdx:checksumAlgorithm_sha256 ; ", "")

    def test_a_changed_notation_is_reported(self, caplog):
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(self._without_algorithm("sha256:AB12"), schema=checksum_schema())["resources"]

        assert resource["checksum"][0]["checksum_value"] == "ab12"
        assert any("only its notation changed" in r.getMessage() and "sha256:AB12" in r.getMessage() for r in caplog.records)

    def test_an_unchanged_value_is_not_reported(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', '"abc123"'), schema=checksum_schema())

        assert not [r for r in caplog.records if "notation" in r.getMessage()]

    @pytest.mark.parametrize("text", ["sha256:AB12", "SHA-256:AB12"])
    def test_the_prefix_is_the_algorithm_when_the_source_gives_none(self, text):
        (resource,) = parse(self._without_algorithm(text), schema=checksum_schema())["resources"]

        assert resource["checksum"] == [{"algorithm": str(SHA256), "checksum_value": "ab12"}]

    def test_the_algorithm_of_the_source_wins_over_the_prefix(self):
        ttl = CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', '"md5:AB12"')

        (resource,) = parse(ttl, schema=checksum_schema())["resources"]

        assert resource["checksum"][0]["algorithm"] == str(SHA256)

    def test_a_prefix_that_is_no_spdx_algorithm_gives_no_algorithm(self):
        (resource,) = parse(self._without_algorithm("whirlpool:AB12"), schema=checksum_schema())["resources"]

        assert resource["checksum"] == [{"checksum_value": "ab12"}]

    def test_an_odd_length_value_is_kept_as_it_is_with_a_warning(self, caplog):
        ttl = CHECKSUM_TTL.replace('"ABC123"^^xsd:hexBinary', '"ABC12"')
        with caplog.at_level(logging.WARNING):
            (resource,) = parse(ttl, schema=checksum_schema())["resources"]

        assert resource["checksum"][0]["checksum_value"] == "ABC12"
        assert any("ABC12" in r.getMessage() for r in caplog.records)

    def test_several_checksums_give_a_warning(self, caplog):
        ttl = CHECKSUM_TTL.replace(
            "spdx:checksum [", "spdx:checksum [ a spdx:Checksum ; spdx:checksumValue \"FF00\"^^xsd:hexBinary ] ,\n    [", 1
        )
        with caplog.at_level(logging.WARNING):
            parse(ttl, schema=checksum_schema())

        assert any("2 spdx:checksum" in r.getMessage() for r in caplog.records)

    def test_several_checksums_are_not_written_silently(self, caplog):
        resource = {
            "id": "r1",
            "uri": str(DIST),
            "checksum": [{"algorithm": str(SHA256), "checksum_value": "ab12"}, {"algorithm": str(SHA256), "checksum_value": "cd34"}],
        }
        with caplog.at_level(logging.WARNING):
            graph = serialize({"resources": [resource]}, schema=checksum_schema())

        (checksum,) = values(graph, SPDX.checksum, DIST)
        assert list(graph.objects(checksum, SPDX.checksumValue)) == [Literal("ab12", datatype=XSD.hexBinary)]
        assert any("2 checksums" in r.getMessage() for r in caplog.records)

    def test_a_prefixed_value_is_written_as_hex_binary(self):
        resource = {"id": "r1", "uri": str(DIST), "checksum": [{"algorithm": str(SHA256), "checksum_value": "sha256:AB12"}]}

        graph = serialize({"resources": [resource]}, schema=checksum_schema())

        (checksum,) = values(graph, SPDX.checksum, DIST)
        assert list(graph.objects(checksum, SPDX.checksumValue)) == [Literal("ab12", datatype=XSD.hexBinary)]


class TestRightsThatCannotBeWritten:
    RIGHTS_SCHEMA = {
        **SCHEMA,
        "resource_fields": [
            *SCHEMA["resource_fields"],
            _field("rights", repeating_subfields=[_field("uri"), _field("label_translated")]),
        ],
    }

    def _write(self, rights, caplog):
        resource = {"id": "r1", "uri": str(DIST), "rights": rights}
        with caplog.at_level(logging.WARNING):
            return serialize({"resources": [resource]}, schema=self.RIGHTS_SCHEMA)

    def test_labels_that_are_not_json_give_a_warning(self, caplog):
        graph = self._write([{"uri": "http://example.org/r", "label_translated": "{not json"}], caplog)

        assert values(graph, DCT.rights, DIST) == [URIRef("http://example.org/r")]
        assert any("not JSON" in r.getMessage() for r in caplog.records)

    def test_a_uri_that_is_not_an_iri_gives_a_warning_and_the_labels_are_kept(self, caplog):
        graph = self._write([{"uri": "no scheme", "label_translated": {"en": "Open"}}], caplog)

        (node,) = values(graph, DCT.rights, DIST)
        assert isinstance(node, BNode)
        assert values(graph, RDFS.label, node) == [Literal("Open", lang="en")]
        assert any("not an IRI" in r.getMessage() for r in caplog.records)

    def test_a_uri_that_is_not_an_iri_and_no_label_writes_nothing(self, caplog):
        graph = self._write([{"uri": "no scheme"}], caplog)

        assert values(graph, DCT.rights, DIST) == []
        assert any("not an IRI" in r.getMessage() for r in caplog.records)


class TestWhatTheSchemaHasNoSubfieldForWarnings:
    def test_a_dropped_contact_point_subfield_gives_a_warning(self, caplog):
        narrow = {
            **SCHEMA,
            "dataset_fields": [
                _field("hdab", repeating_subfields=_agent_subfields()) if f["field_name"] == "hdab" else f
                for f in SCHEMA["dataset_fields"]
            ],
        }
        with caplog.at_level(logging.WARNING):
            (hdab,) = parse(HDAB_TTL, schema=narrow)["hdab"]

        assert "telephone" not in hdab
        messages = [r.getMessage() for r in caplog.records]
        assert any("telephone" in m and "no such subfield" in m for m in messages)
        assert any("opening_hours" in m for m in messages)

    @staticmethod
    def _schema_with_a_narrow_creator():
        creator = _field("creator", repeating_subfields=[_field(n) for n in ("uri", "name", "name_translated", "type")])
        return {**SCHEMA, "dataset_fields": [*SCHEMA["dataset_fields"], creator]}

    def test_every_agent_subfield_the_schema_lacks_gives_a_warning_that_names_the_dataset(self, caplog):
        # the creator of the R8 pack is a name and a type: a source that sends more would lose it without a trace
        ttl = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; dct:creator <http://example.org/creator> .
<http://example.org/creator> a foaf:Agent ;
    foaf:name "Creator" ;
    foaf:mbox <mailto:creator@example.org> ;
    foaf:homepage <http://example.org/home> ;
    dct:identifier "https://ror.org/abc" ;
    dct:spatial <http://publications.europa.eu/resource/authority/country/NLD> .
"""
        with caplog.at_level(logging.WARNING):
            (creator,) = parse(ttl, schema=self._schema_with_a_narrow_creator())["creator"]

        assert set(creator) <= {"uri", "name", "name_translated", "type"}
        messages = [r.getMessage() for r in caplog.records]
        for subfield in ("email", "url", "identifier", "country"):
            assert any(
                subfield in m and "no such subfield" in m and str(DATASET) in m and "creator" in m for m in messages
            ), subfield

    def test_an_agent_with_only_what_the_schema_has_gives_no_warning(self, caplog):
        ttl = AGENT_PREFIXES + """
<http://example.org/dataset> a dcat:Dataset ; dct:creator <http://example.org/creator> .
<http://example.org/creator> a foaf:Agent ; foaf:name "Creator" .
"""
        with caplog.at_level(logging.WARNING):
            (creator,) = parse(ttl, schema=self._schema_with_a_narrow_creator())["creator"]

        assert creator["name"] == "Creator"
        assert not any("no such subfield" in r.getMessage() for r in caplog.records)

    def test_dropped_documentation_of_a_data_service_gives_a_warning(self, caplog):
        resource_fields = [_field("access_services", repeating_subfields=[_field("title")])]
        schema = {**SCHEMA, "resource_fields": resource_fields}
        ttl = POLICY_TTL % "dcat:accessService <http://example.org/service>"
        ttl += ' <http://example.org/service> a dcat:DataService ; dct:title "S" ; foaf:page <http://example.org/doc> .'
        ttl = ttl.replace("@prefix odrl", "@prefix foaf: <http://xmlns.com/foaf/0.1/> .\n@prefix odrl", 1)
        with caplog.at_level(logging.WARNING):
            parse(ttl, schema=schema)

        assert any("documentation" in r.getMessage() and "no such subfield" in r.getMessage() for r in caplog.records)


class TestBlankNodesInText:
    def _multilingual(self, ttl):
        graph = Graph().parse(data=PREFIXES + ttl, format="turtle")
        return _profile(graph)._object_value_multilingual(DATASET, DCT.provenance)

    def test_a_blank_node_without_text_gives_no_text(self):
        texts = self._multilingual("<http://example.org/dataset> dct:provenance [ a dct:ProvenanceStatement ] .")

        assert "".join(texts.values()) == ""

    def test_a_blank_node_gives_its_description(self):
        texts = self._multilingual('<http://example.org/dataset> dct:provenance [ dct:description "Collected yearly"@en ] .')

        assert texts["en"] == "Collected yearly"

    def test_a_literal_and_a_labelled_node_are_kept(self):
        texts = self._multilingual(
            '<http://example.org/dataset> dct:provenance "Plain"@en , [ <http://www.w3.org/2000/01/rdf-schema#label> "Labelled"@nl ] .'
        )

        assert texts["en"] == "Plain" and texts["nl"] == "Labelled"


class TestJsonLikeValues:
    @pytest.mark.parametrize("text", ["1e5", "true", "null", "false", "0", "12"])
    def test_a_string_that_is_not_a_json_list_or_object_is_text(self, text):
        assert EuropeanHealthDCATAPR8Profile._as_list(text) == [text]

    def test_a_json_list_is_decoded(self):
        assert EuropeanHealthDCATAPR8Profile._as_list('["a", "b"]') == ["a", "b"]

    def test_a_blank_string_is_nothing(self):
        assert EuropeanHealthDCATAPR8Profile._as_list("  ") == []

    def test_a_malformed_json_list_is_kept_as_text(self):
        assert EuropeanHealthDCATAPR8Profile._as_list("[oops") == ["[oops"]


class TestAgentValuesThatAreBlank:
    SINGLE = {
        **SCHEMA,
        "dataset_fields": [
            _field("publisher", repeating_subfields=[_field("uri"), _field("name"), _field("url"), _field("email")])
            if f["field_name"] == "publisher"
            else f
            for f in SCHEMA["dataset_fields"]
        ],
    }

    def test_a_blank_homepage_does_not_crash_a_schema_with_one_url(self):
        ttl = (
            AGENT_PREFIXES
            + '<http://example.org/dataset> a dcat:Dataset ; dct:publisher <http://example.org/a> . '
            '<http://example.org/a> a foaf:Agent ; foaf:name "A" ; foaf:homepage "  " .'
        )

        (publisher,) = parse(ttl, schema=self.SINGLE)["publisher"]

        assert not publisher.get("url")


class TestShapesR8RejectsGiveAWarning:
    def test_a_contact_point_with_only_a_telephone_is_written_with_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "telephone": ["+32 2 555 0102"]}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        assert values(graph, CV.contactPoint, agent)
        assert any("no email and no contact page" in r.getMessage() for r in caplog.records)

    def test_opening_hours_without_a_description_give_a_warning(self, caplog):
        agent = {
            "uri": "http://example.org/a",
            "name": "A",
            "email": ["a@example.org"],
            "opening_hours": [{"frequency": ["http://publications.europa.eu/resource/authority/frequency/DAILY"]}],
        }
        with caplog.at_level(logging.WARNING):
            serialize({"hdab": [agent]})

        assert any("no description" in r.getMessage() for r in caplog.records)

    def test_a_complete_contact_point_gives_no_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "email": ["a@example.org"]}]})

        assert not caplog.records


class TestRoundTrips:
    """parse(serialize(x)) gives x back, for what R8 changes about the shape of a value."""

    @staticmethod
    def _round_trip(dataset_dict):
        graph = serialize(dataset_dict)
        return parse(graph.serialize(format="turtle"))

    def test_has_structured_data(self):
        assert self._round_trip({"has_structured_data": True})["has_structured_data"] is True
        assert self._round_trip({"has_structured_data": False})["has_structured_data"] is False

    @pytest.mark.parametrize(
        "key, vocabulary, code",
        [
            ("health_category", "healthcategories", "EHRS"),
            ("health_theme", "health-theme", "HEALTH_SYSTEMS"),
            ("coding_system", "coding-system", "SNOMED-CT"),
        ],
    )
    def test_a_vocabulary_code_comes_back_as_its_iri_and_stays_that(self, key, vocabulary, code):
        iri = f"{HDEU}/{vocabulary}/{code}"
        first = self._round_trip({key: [code]})
        second = self._round_trip({key: first[key]})

        assert first[key] == [iri]
        assert second[key] == [iri]

    def test_a_publisher_type_code_comes_back_as_its_iri(self):
        publisher = {"uri": "http://example.org/a", "name": "A", "email": ["a@example.org"], "type": "non-gov-org"}

        (parsed,) = self._round_trip({"publisher": [publisher]})["publisher"]

        assert parsed["type"] == f"{HDEU}/publisher-type/non-gov-org"

    def test_a_text_that_is_not_a_code_survives(self):
        dataset = self._round_trip({"coding_system": ["LOINC2"]})

        assert dataset["coding_system"] == ["LOINC2"]

    def test_the_quality_certificate(self):
        annotation = {"body": "http://example.org/certificate", "target": "http://example.org/dataset", "motivated_by": "http://www.w3.org/ns/oa#assessing"}

        dataset = self._round_trip({"quality_annotation": [annotation]})

        assert dataset["quality_annotation"] == [annotation]

    def test_the_publisher_note_in_the_default_language(self):
        publisher = {"uri": "http://example.org/a", "name": "A", "email": ["a@example.org"], "publisher_note": {"en": "Quarterly"}}

        (parsed,) = self._round_trip({"publisher": [publisher]})["publisher"]

        assert parsed["publisher_note"]["en"] == "Quarterly"

    def test_a_contact_point_with_opening_hours(self):
        agent = {
            "uri": "http://example.org/a",
            "name": "A",
            "email": ["a@example.org"],
            "telephone": ["+32 2 555 0102"],
            "opening_hours": [{"description_translated": {"en": "Weekdays"}, "frequency": ["http://publications.europa.eu/resource/authority/frequency/DAILY"]}],
        }

        (parsed,) = self._round_trip({"hdab": [agent]})["hdab"]

        for key in ("email", "telephone", "opening_hours"):
            assert parsed[key] == agent[key], key


class TestBlankContactValues:
    """A contact value that is only whitespace is not a value, whatever the schema says."""

    def test_a_whitespace_only_email_is_dropped_when_the_schema_holds_one(self):
        single_email = [
            _field(n, **(LISTED if n in ("url", "telephone") else {}))
            for n in ("uri", "name", "name_translated", "email", "url", "type", "publisher_note", *CONTACT_POINT)
        ]
        schema = {
            **SCHEMA,
            "dataset_fields": [
                _field("publisher", repeating_subfields=single_email) if f["field_name"] == "publisher" else f
                for f in SCHEMA["dataset_fields"]
            ],
        }
        turtle = PREFIXES + """
@prefix cv: <http://data.europa.eu/m8g/> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<http://example.org/dataset> a dcat:Dataset ; dct:publisher <http://example.org/publisher> .
<http://example.org/publisher> a foaf:Agent ;
    cv:contactPoint [ a cv:ContactPoint ; cv:email " " ] .
"""
        (publisher,) = parse(turtle, schema=schema)["publisher"]

        assert not publisher.get("email")


class TestQualityAnnotationMotivation:
    """oa:motivatedBy has an IRI range: a literal motivation is not read, and an IRI round-trips."""

    ANNOTATION_TTL = PREFIXES + """
@prefix dqv: <http://www.w3.org/ns/dqv#> .
@prefix oa: <http://www.w3.org/ns/oa#> .
<http://example.org/dataset> a dcat:Dataset ;
    dqv:hasQualityAnnotation [ a oa:Annotation ;
        oa:hasBody <https://quality.example.org/certificates/1> ;
        oa:hasTarget <http://example.org/dataset> ;
        oa:motivatedBy MOTIVATION ] .
"""

    def test_a_literal_motivation_is_ignored_with_a_warning(self, caplog):
        turtle = self.ANNOTATION_TTL.replace("MOTIVATION", '"assessed by a person"')
        with caplog.at_level(logging.WARNING):
            dataset = parse(turtle, EuropeanHealthDCATAPProfile)

        (annotation,) = dataset["quality_annotation"]
        assert "motivated_by" not in annotation
        assert annotation["body"] == "https://quality.example.org/certificates/1"
        assert any("motivat" in r.getMessage() for r in caplog.records)

    def test_an_iri_motivation_is_read_and_written_back_as_an_iri(self):
        turtle = self.ANNOTATION_TTL.replace("MOTIVATION", "dqv:qualityAssessment")
        dataset = parse(turtle, EuropeanHealthDCATAPProfile)
        assert dataset["quality_annotation"][0]["motivated_by"] == "http://www.w3.org/ns/dqv#qualityAssessment"

        graph = serialize(dataset, EuropeanHealthDCATAPProfile)
        (annotation,) = values(graph, DQV.hasQualityAnnotation)
        assert values(graph, OA.motivatedBy, annotation) == [URIRef("http://www.w3.org/ns/dqv#qualityAssessment")]

    def test_a_literal_motivation_is_not_written(self):
        dataset = {"quality_annotation": [{
            "body": "https://quality.example.org/certificates/1",
            "target": "http://example.org/dataset",
            "motivated_by": "assessed by a person",
        }]}
        graph = serialize(dataset, EuropeanHealthDCATAPProfile)

        (annotation,) = values(graph, DQV.hasQualityAnnotation)
        assert values(graph, OA.motivatedBy, annotation) == []


class TestQualityAnnotationIris:
    """The body, the target and the motivation of a quality annotation are IRIs, and an IRI stays one."""

    TTL = PREFIXES + """
@prefix dqv: <http://www.w3.org/ns/dqv#> .
@prefix oa: <http://www.w3.org/ns/oa#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<http://example.org/dataset> a dcat:Dataset ;
    dqv:hasQualityAnnotation [ a oa:Annotation ;
        oa:hasBody <https://quality.example.org/certificates/1> ;
        oa:hasTarget <http://example.org/dataset> %s ] .
%s
"""
    BODY = "https://quality.example.org/certificates/1"

    @pytest.mark.parametrize("profile_class", [EuropeanHealthDCATAPProfile, EuropeanHealthDCATAPR8Profile])
    def test_a_body_with_a_label_is_still_read_as_the_iri(self, profile_class):
        turtle = self.TTL % ("", f'<{self.BODY}> rdfs:label "Certificate 1" .')

        (annotation,) = parse(turtle, profile_class)["quality_annotation"]

        assert annotation["body"] == self.BODY

    @pytest.mark.parametrize("profile_class", [EuropeanHealthDCATAPProfile, EuropeanHealthDCATAPR8Profile])
    def test_a_target_with_a_label_is_still_read_as_the_iri(self, profile_class):
        turtle = self.TTL % ("", '<http://example.org/dataset> rdfs:label "The dataset" .')

        (annotation,) = parse(turtle, profile_class)["quality_annotation"]

        assert annotation["target"] == "http://example.org/dataset"

    def test_a_body_that_is_a_literal_drops_the_annotation(self):
        turtle = self.TTL.replace("oa:hasBody <https://quality.example.org/certificates/1>", 'oa:hasBody "text"') % ("", "")

        assert not parse(turtle, EuropeanHealthDCATAPProfile).get("quality_annotation")

    @pytest.mark.parametrize(
        "order",
        [
            "; oa:motivatedBy <http://example.org/m2> , <http://example.org/m1>",
            "; oa:motivatedBy <http://example.org/m1> , <http://example.org/m2>",
        ],
    )
    def test_several_motivations_keep_the_same_one_and_say_what_is_dropped(self, order, caplog):
        with caplog.at_level(logging.WARNING):
            (annotation,) = parse(self.TTL % (order, ""), EuropeanHealthDCATAPProfile)["quality_annotation"]

        assert annotation["motivated_by"] == "http://example.org/m1"
        message = next(r.getMessage() for r in caplog.records if "oa:motivatedBy" in r.getMessage())
        assert "m1" in message and "m2" in message

    def test_one_motivation_gives_no_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            parse(self.TTL % ("; oa:motivatedBy <http://example.org/m1>", ""), EuropeanHealthDCATAPProfile)

        assert not caplog.records

    def test_an_iri_that_is_not_http_is_called_what_it_is(self, caplog):
        with caplog.at_level(logging.WARNING):
            (annotation,) = parse(
                self.TTL % ("; oa:motivatedBy <urn:example:motivation>", ""), EuropeanHealthDCATAPProfile
            )["quality_annotation"]

        assert "motivated_by" not in annotation
        assert any("not an http(s) IRI" in r.getMessage() for r in caplog.records)


class TestQualityAnnotationBodyAndTarget:
    """The CKAN field holds one body and one target. What the source gives beyond that is said in the log,
    as it is for the motivation, and an annotation that cannot be read is not dropped silently."""

    TTL = PREFIXES + """
@prefix dqv: <http://www.w3.org/ns/dqv#> .
@prefix oa: <http://www.w3.org/ns/oa#> .
<http://example.org/dataset> a dcat:Dataset ;
    dqv:hasQualityAnnotation [ a oa:Annotation ; %s ] .
"""
    TARGET = "oa:hasTarget <http://example.org/dataset>"
    BODY = "oa:hasBody <https://quality.example.org/certificates/1>"

    def read(self, statements, caplog, profile_class=EuropeanHealthDCATAPProfile):
        with caplog.at_level(logging.WARNING):
            dataset = parse(self.TTL % statements, profile_class)
        return dataset.get("quality_annotation"), [r.getMessage() for r in caplog.records]

    @pytest.mark.parametrize("profile_class", [EuropeanHealthDCATAPProfile, EuropeanHealthDCATAPR8Profile])
    @pytest.mark.parametrize(
        "bodies",
        [
            "oa:hasBody <https://quality.example.org/certificates/2> , <https://quality.example.org/certificates/1>",
            "oa:hasBody <https://quality.example.org/certificates/1> , <https://quality.example.org/certificates/2>",
        ],
    )
    def test_several_bodies_keep_the_same_one_and_say_what_is_dropped(self, bodies, profile_class, caplog):
        (annotation,), messages = self.read(f"{bodies} ; {self.TARGET}", caplog, profile_class)

        assert annotation["body"] == "https://quality.example.org/certificates/1"
        (message,) = [m for m in messages if "oa:hasBody" in m]
        assert "certificates/1" in message and "certificates/2" in message

    @pytest.mark.parametrize(
        "targets",
        [
            "oa:hasTarget <http://example.org/t2> , <http://example.org/t1>",
            "oa:hasTarget <http://example.org/t1> , <http://example.org/t2>",
        ],
    )
    def test_several_targets_keep_the_same_one_and_say_what_is_dropped(self, targets, caplog):
        (annotation,), messages = self.read(f"{self.BODY} ; {targets}", caplog)

        assert annotation["target"] == "http://example.org/t1"
        (message,) = [m for m in messages if "oa:hasTarget" in m]
        assert "t1" in message and "t2" in message

    def test_a_body_that_is_not_an_iri_is_said_not_to_be_read_next_to_one_that_is(self, caplog):
        (annotation,), messages = self.read(
            f'oa:hasBody "text" , <https://quality.example.org/certificates/1> ; {self.TARGET}', caplog
        )

        assert annotation["body"] == "https://quality.example.org/certificates/1"
        assert any("oa:hasBody" in m and "not an http(s) IRI" in m for m in messages)

    @pytest.mark.parametrize(
        ["statements", "missing"],
        [
            (f'oa:hasBody "text" ; {TARGET}', "body"),
            (f"oa:hasBody <urn:example:body> ; {TARGET}", "body"),
            (BODY, "target"),
            ('oa:hasBody "text"', "body and target"),
        ],
    )
    def test_an_annotation_without_a_usable_body_or_target_is_dropped_with_a_warning(
        self, statements, missing, caplog
    ):
        annotations, messages = self.read(statements, caplog)

        assert not annotations
        assert any(f"without an http(s) IRI as its {missing}; it is not read" in m for m in messages)

    def test_one_body_and_one_target_give_no_warning(self, caplog):
        (annotation,), messages = self.read(f"{self.BODY} ; {self.TARGET}", caplog)

        assert annotation == {
            "body": "https://quality.example.org/certificates/1",
            "target": "http://example.org/dataset",
        }
        assert messages == []


class TestWhitespaceOnlyContactPages:
    CONTACT_PAGE = PREFIXES + """
@prefix cv: <http://data.europa.eu/m8g/> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
<http://example.org/dataset> a dcat:Dataset ; dct:publisher <http://example.org/publisher> .
<http://example.org/publisher> a foaf:Agent ; foaf:name "P" ;
    cv:contactPoint [ a cv:ContactPoint ; cv:contactPage " " ; cv:email "p@example.org" ] .
"""

    def test_a_whitespace_only_contact_page_is_not_read(self):
        (publisher,) = parse(self.CONTACT_PAGE)["publisher"]

        assert not publisher.get("url")
        assert publisher["email"] == ["p@example.org"]

    def test_a_whitespace_only_contact_page_is_not_read_when_the_schema_holds_one(self):
        single = {
            **SCHEMA,
            "dataset_fields": [
                _field(
                    "publisher",
                    repeating_subfields=[
                        _field(n, **(LISTED if n in ("email", "telephone") else {}))
                        for n in ("uri", "name", "name_translated", "email", "url", "type", "publisher_note", *CONTACT_POINT)
                    ],
                )
                if f["field_name"] == "publisher"
                else f
                for f in SCHEMA["dataset_fields"]
            ],
        }

        (publisher,) = parse(self.CONTACT_PAGE, schema=single)["publisher"]

        assert not publisher.get("url")

    def test_a_whitespace_only_url_of_a_dataset_contact_is_not_written(self):
        graph = serialize({"contact": [{"name": "C", "email": "c@example.org", "url": [" "]}]})

        (contact,) = values(graph, DCAT.contactPoint)
        assert values(graph, VCARD.hasURL, contact) == []

    def test_a_whitespace_only_url_of_an_agent_is_not_written(self):
        graph = serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "email": ["a@example.org"], "url": [" "]}]})

        (agent,) = values(graph, HEALTHDCATAP.hdab)
        (contact_point,) = values(graph, CV.contactPoint, agent)
        assert values(graph, CV.contactPage, contact_point) == []


class TestAValueWithoutASchemeIsNotWrittenAsAnIri:
    """Where a property takes an IRI, ``www.example.org`` must not become the relative IRI ``<www.example.org>``."""

    BAD = "www.example.org/page"
    GOOD = "https://example.org/page"

    def _graph(self, site, value):
        hours = [{"description_translated": {"en": "Weekdays"}, "frequency": [value]}]
        sites = {
            "contact page": lambda: serialize({"hdab": [{"uri": "http://example.org/a", "name": "A", "url": [value]}]}),
            "opening hours frequency": lambda: serialize(
                {"hdab": [{"uri": "http://example.org/a", "name": "A", "email": ["a@example.org"], "opening_hours": hours}]}
            ),
            "variable table url": lambda: serialize(
                {"variables": [{"title_translated": {"en": "V"}, "tables": [{"url": value, "columns": []}]}]}
            ),
            "variable column property url": lambda: serialize(
                {"variables": [{"title_translated": {"en": "V"}, "tables": [{"columns": [{"name": "c", "property_url": value}]}]}]}
            ),
            "access url": lambda: serialize(
                {"resources": [{"id": "r1", "uri": str(DIST), "access_url": [value]}]}, schema=TestIrisFromCkanValuesAreCleaned.SCHEMA_WITH_LISTS
            ),
            "service documentation": lambda: serialize(
                {"resources": [{"id": "r1", "uri": str(DIST), "access_services": [{"uri": "http://example.org/s", "documentation": [value]}]}]}
            ),
            "landing page": lambda: serialize({"url": [value]}, schema=listed_schema()),
            "attribution agent": lambda: serialize({"qualified_attribution": [{"agent": [value], "role": ["http://example.org/role"]}]}),
        }
        return sites[site]()

    SITES = [
        "contact page",
        "opening hours frequency",
        "variable table url",
        "variable column property url",
        "access url",
        "service documentation",
        "landing page",
        "attribution agent",
    ]

    @staticmethod
    def _relative_iris(graph):
        return [o for _, _, o in graph if isinstance(o, URIRef) and ":" not in str(o)]

    @pytest.mark.parametrize("site", SITES)
    def test_a_value_without_a_scheme_is_not_written_and_is_reported(self, site, caplog):
        with caplog.at_level(logging.WARNING):
            graph = self._graph(site, self.BAD)

        assert not self._relative_iris(graph)
        assert not any(self.BAD in str(o) for _, _, o in graph if isinstance(o, URIRef))
        assert any(self.BAD in r.getMessage() and "is not an IRI" in r.getMessage() for r in caplog.records)

    @pytest.mark.parametrize("site", SITES)
    def test_a_value_with_a_scheme_is_written_and_not_reported(self, site, caplog):
        with caplog.at_level(logging.WARNING):
            graph = self._graph(site, self.GOOD)

        assert URIRef(self.GOOD) in {o for _, _, o in graph}
        assert not [r for r in caplog.records if "is not an IRI" in r.getMessage()]

    def test_the_contact_url_of_the_shared_writer_follows_the_same_rule(self, caplog):
        graph = Graph()
        with caplog.at_level(logging.WARNING):
            _profile(graph, EuropeanHealthDCATAPProfile)._add_contact_to_graph(
                DATASET, DCAT.contactPoint, {"name": "C", "url": [self.BAD, self.GOOD]}
            )

        urls = {o for _, _, o in graph if isinstance(o, URIRef) and "page" in str(o)}
        assert urls == {URIRef(self.GOOD)}
        assert any(self.BAD in r.getMessage() for r in caplog.records)

    @pytest.mark.parametrize("key", ["access_url", "download_url"])
    def test_a_single_valued_url_without_a_scheme_is_not_written_either(self, key, caplog):
        with caplog.at_level(logging.WARNING):
            graph = serialize({"resources": [{"id": "r1", "uri": str(DIST), key: self.BAD}]})

        assert not self._relative_iris(graph)
        assert any(self.BAD in r.getMessage() and "is not an IRI" in r.getMessage() for r in caplog.records)
