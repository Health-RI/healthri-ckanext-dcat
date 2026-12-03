import json
import logging
import re

from rdflib import DCAT, FOAF, PROV, RDF, RDFS, XSD, BNode, Literal, URIRef
from rdflib.namespace import DCTERMS as DCT
from rdflib.namespace import SKOS, Namespace

from ckanext.dcat.profiles.base import IRI_SCHEME, SPDX, VCARD, CleanedURIRef, URIRefOrLiteral
from ckanext.dcat.profiles.health_rdf_helpers import CSVW, HealthRDFHelpers
from ckanext.dcat.profiles.r8_authority_codes import AUTHORITY_CODES
from ckanext.dcat.schema_fields import is_multiple_text, subfield, subfield_is_multiple_text
from ckanext.dcat.utils import resource_uri
from ckanext.dcat.profiles.euro_health_dcat_ap import (
    DPV,
    DQV,
    HEALTHDCATAP,
    OA,
    EuropeanHealthDCATAPProfile,
)

log = logging.getLogger(__name__)

# IRIs. What is read from the graph is taken as it is. What is written from a CKAN value goes through
# CleanedURIRef, which encodes the characters that are not allowed in an IRI (a space, say) instead of
# writing a term that cannot be serialized.
HEX_BINARY = re.compile(r"^(?:[0-9a-fA-F]{2})+$")
HEX_WITH_COLONS = re.compile(r"^(?:[0-9a-fA-F]{2}:)+[0-9a-fA-F]{2}$")
HEX_DIGITS = re.compile(r"^[0-9a-fA-F]+$")
ALGORITHM_PREFIX = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
# The members of spdx:checksumAlgorithm (SPDX 2.3): the prefix of a checksum value may name one of them
SPDX_CHECKSUM_ALGORITHMS = frozenset(
    (
        "adler32", "blake2b256", "blake2b384", "blake2b512", "blake3", "md2", "md4", "md5", "md6",
        "sha1", "sha224", "sha256", "sha384", "sha512", "sha3_256", "sha3_384", "sha3_512",
    )
)

# Core Vocabularies (the CPSV-AP contact point R8 requires on every health agent)
CV = Namespace("http://data.europa.eu/m8g/")
ODRL = Namespace("http://www.w3.org/ns/odrl/2/")
TIME = Namespace("http://www.w3.org/2006/time#")
GEODCATAP = Namespace("http://data.europa.eu/930/")

namespaces = {
    "cv": CV,
    "time": TIME,
    "csvw": CSVW,
    "geodcatap": GEODCATAP,
    "dqv": DQV,
    "oa": OA,
}

# Agents R8 adds to the dataset: CKAN field and predicate
R8_AGENTS = (
    ("custodian", GEODCATAP.custodian),
    ("hdab_coordinator", HEALTHDCATAP.hdabCoordinator),
)

# Subfields R8 adds to the contact point of an agent. A parsed value for a subfield the
# loaded schema does not define is dropped, so the parsed dataset validates against it.
CONTACT_POINT_SUBFIELDS = ("telephone", "opening_hours", "special_opening_hours")
AGENT_FIELDS = ("publisher", "hdab", "custodian", "hdab_coordinator")
# Every agent field is checked against the loaded schema, the creator too (it is a field of its own, with the
# narrow agent of the R8 pack: no e-mail, contact page, identifier or country)
CHECKED_AGENT_FIELDS = ("creator", *AGENT_FIELDS)

# Predicates of the HealthDCAT-AP profile that R8 replaces on an agent
LEGACY_AGENT_PREDICATES = (
    VCARD.hasEmail,
    FOAF.homepage,
    HEALTHDCATAP.publisherNote,
    HEALTHDCATAP.publisherType,
)

# R8 types what these properties point to (the range shapes of HealthDCAT-AP Release 8). Free text
# cannot have a class, so it becomes a typed node holding the text in the given property.
# An IRI gets the class too, where the data behind it usually carries none: the dpv
# vocabulary is not imported by R8's validation, and a coding system is a dct:Standard.
# A health category or theme IRI stays as it is: it is a concept of the EU vocabularies, which
# supply the class and the preferred label that a typed concept would be required to have.
TYPED_OBJECTS = (
    # predicate, class, property for free text, type an IRI
    (HEALTHDCATAP.hasCodingSystem, DCT.Standard, DCT.title, True),
    (DCT.conformsTo, DCT.Standard, DCT.title, True),
    (HEALTHDCATAP.healthCategory, SKOS.Concept, SKOS.prefLabel, False),
    (HEALTHDCATAP.healthTheme, SKOS.Concept, SKOS.prefLabel, False),
    (DPV.hasLegalBasis, DPV.LegalBasis, DCT.description, True),
    (DPV.hasPersonalData, DPV.PersonalData, DCT.description, True),
    (DPV.hasPurpose, DPV.Purpose, DCT.description, True),
)

# The controlled vocabularies R8 requires, all under one host.
# A bare code is written as the IRI of its vocabulary only when it is one of the codes of that closed
# vocabulary (r8_authority_codes). A value that is already an IRI (Wikidata and ADMS ones included) or is
# not such a code (a version number, an acronym, a word) is left alone and goes on as text.
HDEU_AUTHORITY = "https://hdeu-dcat.data.health.europa.eu/resource/authority"
VOCABULARIES = {
    "healthcategories": [HEALTHDCATAP.healthCategory],
    "health-theme": [HEALTHDCATAP.healthTheme],
    "coding-system": [HEALTHDCATAP.hasCodingSystem],
    "standard": [DCT.conformsTo],
}
# Agents (publisher type), and the activity behind prov:wasGeneratedBy (health activity type)
PUBLISHER_TYPE = "publisher-type"
HEALTH_ACTIVITY_TYPE = "health-activity"
AGENT_PREDICATES = (DCT.publisher, DCT.creator, HEALTHDCATAP.hdab, GEODCATAP.custodian, HEALTHDCATAP.hdabCoordinator)

# R8 allows several values where the CKAN field holds one. When the loaded schema keeps the field
# single-valued (`identifier` always; `dcat_type` and `url` unless the schema lists them, see LISTABLE),
# the first value is kept and the others are dropped, with a warning. `identifier` stays
# single-valued by decision: consumers of the catalogue read it as one string.
SINGLE_VALUED = (
    (DCT.identifier, "identifier"),
    (DCT.type, "dcat_type"),
    (DCAT.landingPage, "url"),
)
# Statement properties (0..n) whose CKAN field holds one text per language: several statements in one language
# are joined, none is lost (see _object_value_multilingual). Every other multilingual property keeps one value.
JOINED_PREDICATES = (DCT.provenance, DCAT.endpointDescription)
# R8 gives these 0..*: lists when the loaded schema declares them as multiple values, single-valued otherwise.
LISTABLE = (
    ("url", DCAT.landingPage),
    ("dcat_type", DCT.type),
)

# Distribution properties that R8 gives 0..*. Rights are a separate case, see _distribution_field_is_list.
LISTABLE_DISTRIBUTION = (
    ("access_url", DCAT.accessURL),
    ("download_url", DCAT.downloadURL),
)

# R8 gives the title (1..*), the description and the endpoint description (0..*) of a data service one
# value per language: language maps when the loaded schema declares them as such, a single text otherwise.
MULTILINGUAL_SERVICE_FIELDS = (
    ("title", DCT.title),
    ("description", DCT.description),
    ("endpoint_description", DCAT.endpointDescription),
)
IRI_ONLY = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://\S+$")

BOOLEANS = {"true": True, "1": True, "false": False, "0": False}


class EuropeanHealthDCATAPR8Profile(HealthRDFHelpers, EuropeanHealthDCATAPProfile):
    """
    A profile implementing HealthDCAT-AP Release 8.

    It builds on the HealthDCAT-AP profile and overrides only where R8 differs, so the
    fields and mapping R8 shares with it stay in one place. The CKAN field names are
    the profile-neutral ones; only the RDF mapping depends on the version.

    https://data.health.europa.eu/healthdcat-ap/releases/release-8/
    """

    def parse_dataset(self, dataset_dict, dataset_ref):
        dataset_dict = super().parse_dataset(dataset_dict, dataset_ref)

        # Not an R8 property, and the R8 schema has no field for it
        dataset_dict.pop("trusted_data_holder", None)

        alternative_titles = self._object_value_list(dataset_ref, DCT.alternative)
        if alternative_titles:
            dataset_dict["alternative_title"] = alternative_titles

        structured_data = self._object_value(dataset_ref, HEALTHDCATAP.hasStructuredData)
        if structured_data:
            if structured_data.strip().lower() in BOOLEANS:
                dataset_dict["has_structured_data"] = BOOLEANS[structured_data.strip().lower()]
            else:
                log.warning(
                    "%s has healthdcatap:hasStructuredData %r, which is not a boolean; it is not read",
                    dataset_ref,
                    structured_data,
                )

        for key, predicate in R8_AGENTS:
            agents = self._agents_details(dataset_ref, predicate)
            if agents:
                dataset_dict[key] = agents
            if len(agents) > 1:
                log.warning(
                    "%s has %d %s agents but R8 allows one; all are read, only the first is written",
                    dataset_ref,
                    len(agents),
                    key,
                )

        variables = self._parse_variables(dataset_ref)
        if variables:
            dataset_dict["variables"] = variables

        for predicate, field in SINGLE_VALUED:
            if not self._dataset_field_is_list(field):
                values = self._warn_about_dropped_values(dataset_ref, predicate, field)
                self._keep_the_first_value(dataset_dict, field, values)
        self._read_the_listed_fields(dataset_dict, dataset_ref)
        self._warn_about_dropped_values_of_distributions(dataset_dict, dataset_ref)

        self._parse_distribution_lists(dataset_dict, dataset_ref)
        self._parse_checksums(dataset_dict)
        self._parse_access_service_details(dataset_dict)
        self._parse_has_policy(dataset_dict, dataset_ref)
        self._make_contact_urls_single(dataset_dict)
        self._drop_what_the_schema_has_no_subfield_for(dataset_dict, dataset_ref)
        self._drop_what_is_not_an_r8_distribution_property(dataset_dict)

        return dataset_dict

    def graph_from_dataset(self, dataset_dict, dataset_ref):
        listed = {key: None for key, _ in LISTABLE if self._dataset_field_is_list(key)}
        resources = [self._resource_for_the_shared_writer(resource) for resource in dataset_dict.get("resources", [])]
        shared = {**dataset_dict, **listed, "qualified_attribution": [], "resources": resources}
        # Not an R8 property: it is neither read (see parse_dataset) nor written
        shared.pop("trusted_data_holder", None)
        super().graph_from_dataset(shared, dataset_ref)
        self._add_qualified_attributions(dataset_ref, dataset_dict)
        self._add_the_listed_fields(dataset_ref, dataset_dict, listed)

        for prefix, namespace in namespaces.items():
            self.g.bind(prefix, namespace)
        self.g.bind("odrl", ODRL)

        for key, predicate in R8_AGENTS:
            self._add_agents(dataset_ref, dataset_dict, key, predicate, first_only=True)
        self._add_variables(dataset_ref, self._get_dict_value(dataset_dict, "variables"))

        self._add_list_triples_from_dict(
            dataset_dict,
            dataset_ref,
            [("alternative_title", DCT.alternative, None, Literal)],
        )

        structured_data = self._get_dict_value(dataset_dict, "has_structured_data")
        if structured_data not in (None, ""):
            known = BOOLEANS.get(str(structured_data).strip().lower())
            if known is None:
                log.warning(
                    "has_structured_data %r of %s is not a boolean; it is not written", structured_data, dataset_ref
                )
            else:
                self.g.add((dataset_ref, HEALTHDCATAP.hasStructuredData, Literal(known, datatype=XSD.boolean)))

        self._expand_vocabulary_codes(dataset_ref)
        self._type_the_objects(dataset_ref)
        self._write_code_values_as_literals(dataset_ref)
        self._write_quality_annotations_as_certificates(dataset_ref)

        for resource_dict in dataset_dict.get("resources", []):
            self._graph_from_resource(resource_dict)

    def _warn_about_dropped_values(self, subject_ref, predicate, field):
        """The values of a property the loaded schema holds once, sorted: the first is the one to keep."""
        values = sorted({str(value) for value in self.g.objects(subject_ref, predicate)})
        if len(values) > 1:
            log.warning(
                "%s has %d values for %s but the field %s holds one; only the first is kept (%r), dropped: %s",
                subject_ref,
                len(values),
                predicate,
                field,
                values[0],
                ", ".join(repr(value) for value in values[1:]),
            )
        return values

    def _keep_the_first_value(self, dataset_dict, field, values):
        """What the shared parse kept of several values depends on the order of the graph; keep the first by sorting."""
        if len(values) < 2:
            return
        if field in dataset_dict:
            dataset_dict[field] = values[0]
        for extra in dataset_dict.get("extras", []):
            if extra.get("key") == field:
                extra["value"] = values[0]

    def _expand_vocabulary_codes(self, dataset_ref):
        for vocabulary, predicates in VOCABULARIES.items():
            for predicate in predicates:
                self._expand_codes(dataset_ref, predicate, vocabulary)

        for predicate in AGENT_PREDICATES:
            for agent_ref in list(self.g.objects(dataset_ref, predicate)):
                self._expand_codes(agent_ref, DCT.type, PUBLISHER_TYPE)

        for activity_ref in list(self.g.objects(dataset_ref, PROV.wasGeneratedBy)):
            self._expand_codes(activity_ref, DCT.type, HEALTH_ACTIVITY_TYPE)

    def _expand_codes(self, subject, predicate, vocabulary):
        codes = AUTHORITY_CODES[vocabulary]
        for value in list(self.g.objects(subject, predicate)):
            # A bare code is a literal, or a relative IRI where the serializer wraps it in URIRef
            if isinstance(value, (Literal, URIRef)) and str(value) in codes:
                self.g.remove((subject, predicate, value))
                self.g.add((subject, predicate, URIRef(f"{HDEU_AUTHORITY}/{vocabulary}/{value}")))
                log.info("%s: the code %r of %s is written as an IRI of the %s vocabulary", subject, str(value), predicate, vocabulary)
            elif isinstance(value, URIRef) and not IRI_SCHEME.match(str(value)):
                # Not a code of the vocabulary and not an IRI either: keep the text as text, not as a relative IRI
                self.g.remove((subject, predicate, value))
                self.g.add((subject, predicate, Literal(str(value))))
                self._warn_about_text_for_an_iri(subject, predicate, value, vocabulary)
            elif isinstance(value, Literal) and not IRI_SCHEME.match(str(value)):
                self._warn_about_text_for_an_iri(subject, predicate, value, vocabulary)

    @staticmethod
    def _warn_about_text_for_an_iri(subject, predicate, value, vocabulary):
        """R8 wants an IRI of the vocabulary here (sh:nodeKind sh:BlankNodeOrIRI); a text that is not one of its
        codes cannot become one, so it is published as text and the export will not validate."""
        log.warning(
            "%s: %r of %s is neither a code of the %s vocabulary nor an IRI; it is written as text, which R8 does not accept",
            subject,
            str(value),
            predicate,
            vocabulary,
        )

    def _type_the_objects(self, dataset_ref):
        for predicate, rdf_class, text_predicate, type_iris in TYPED_OBJECTS:
            for value in list(self.g.objects(dataset_ref, predicate)):
                if isinstance(value, URIRef):
                    if type_iris:
                        self.g.add((value, RDF.type, rdf_class))
                elif isinstance(value, Literal):
                    self.g.remove((dataset_ref, predicate, value))
                    node = BNode()
                    self.g.add((dataset_ref, predicate, node))
                    self.g.add((node, RDF.type, rdf_class))
                    self.g.add((node, text_predicate, value))

    def _write_code_values_as_literals(self, dataset_ref):
        """R8 gives hasCodeValues a literal range; the HealthDCAT-AP profile writes an IRI for http(s) values."""
        for value in list(self.g.objects(dataset_ref, HEALTHDCATAP.hasCodeValues)):
            if isinstance(value, URIRef):
                self.g.remove((dataset_ref, HEALTHDCATAP.hasCodeValues, value))
                self.g.add((dataset_ref, HEALTHDCATAP.hasCodeValues, Literal(str(value))))

    def _write_quality_annotations_as_certificates(self, dataset_ref):
        """R8's range for dqv:hasQualityAnnotation is dqv:QualityCertificate, not oa:Annotation."""
        for annotation_ref in self.g.objects(dataset_ref, DQV.hasQualityAnnotation):
            self.g.remove((annotation_ref, RDF.type, OA.Annotation))
            self.g.add((annotation_ref, RDF.type, DQV.QualityCertificate))

    # --- agents: the contact data of an agent is one cv:contactPoint ---------------------

    def _agents_details(self, subject, predicate, *args, **kwargs):
        """
        R8 puts the email and the contact page of an agent on a cv:ContactPoint, and the
        publisher note on dct:description. The flat vcard and foaf terms of HealthDCAT-AP
        are still read, for agents that carry them.

        The extra arguments are those of the parent method, which calls itself (with
        ``_visited`` and ``_depth``) in newer versions of ckanext-dcat and skips the agents it
        has visited: the agents are paired with their nodes without those.
        """
        agents = super()._agents_details(subject, predicate, *args, **kwargs)
        visited = kwargs.get("_visited") or ()
        agent_refs = [ref for ref in self.g.objects(subject, predicate) if ref not in visited]
        for agent, agent_ref in zip(agents, agent_refs):
            self._read_contact_point(agent, agent_ref)
            self._match_the_contact_subfields_to_the_schema(agent)
            if predicate == DCT.publisher:
                self._read_description_as_note(agent, agent_ref)
        return agents

    def _read_contact_point(self, agent, agent_ref):
        contact_points = self._sorted_nodes(agent_ref, CV.contactPoint)
        if not contact_points:
            return
        if len(contact_points) > 1:
            log.warning(
                "%s has %d cv:contactPoint nodes but R8 allows one; only the first is read",
                agent_ref,
                len(contact_points),
            )
        contact_point = contact_points[0]

        # cv:email, cv:contactPage and cv:telephone are 0..n on a cv:ContactPoint
        for key, predicate in (("email", CV.email), ("url", CV.contactPage), ("telephone", CV.telephone)):
            found = sorted(
                {
                    text
                    for text in (
                        (self._without_mailto(str(value)) if key == "email" else str(value)).strip()
                        for value in self.g.objects(contact_point, predicate)
                    )
                    if text
                }
            )
            if not found:
                continue
            if self._agent_subfield_is_list(key):
                agent[key] = found
            else:
                if len(found) > 1:
                    log.warning(
                        "%s has %d values for %s but the loaded schema holds one; only the first is kept",
                        agent_ref,
                        len(found),
                        key,
                    )
                agent[key] = found[0]

        for key, predicate in (
            ("opening_hours", CV.openingHours),
            ("special_opening_hours", CV.specialOpeningHoursSpecification),
        ):
            hours = self._temporal_entities(contact_point, predicate, self._frequency_is_list(key))
            if hours:
                agent[key] = hours

    def _read_description_as_note(self, agent, agent_ref):
        note = self._object_value(agent_ref, DCT.description, multilingual=True)
        if any(note.values()) and not any((agent.get("publisher_note") or {}).values()):
            agent["publisher_note"] = note

    def _add_agents(self, dataset_ref, dataset_dict, agent_key, rdf_predicate, first_only=False):
        agents = dataset_dict.get(agent_key)
        if agent_key not in AGENT_FIELDS:
            return super()._add_agents(dataset_ref, dataset_dict, agent_key, rdf_predicate, first_only)
        if not (isinstance(agents, list) and agents and self._not_empty_dict(agents[0])):
            return

        if first_only and len(agents) > 1:
            log.warning(
                "%s has %d %s agents but R8 allows one; only the first is written",
                dataset_ref,
                len(agents),
                agent_key,
            )
        for agent in agents[:1] if first_only else agents:
            known = set(self.g.objects(dataset_ref, rdf_predicate))
            super()._add_agents(dataset_ref, {agent_key: [agent]}, agent_key, rdf_predicate)
            added = set(self.g.objects(dataset_ref, rdf_predicate)) - known
            agent_ref = CleanedURIRef(agent["uri"]) if agent.get("uri") else next(iter(added), None)
            if agent_ref is not None:
                self._write_r8_agent(agent_ref, agent)

    def _write_r8_agent(self, agent_ref, agent):
        for predicate in LEGACY_AGENT_PREDICATES:
            self.g.remove((agent_ref, predicate, None))

        self._write_publisher_note(agent_ref, agent.get("publisher_note"))

        if any(self.g.objects(agent_ref, CV.contactPoint)):
            # The same agent in another role: R8 allows one contact point
            return

        emails = self._strings(agent.get("email"))
        pages = self._strings(agent.get("url"))
        telephones = self._strings(agent.get("telephone"))
        hours = self._as_list_of_dicts(agent.get("opening_hours"))
        special_hours = self._as_list_of_dicts(agent.get("special_opening_hours"))
        if not (emails or pages or telephones or hours or special_hours):
            return
        if not (emails or pages):
            log.warning("the contact point of %s has no email and no contact page but R8 requires one of them", agent_ref)

        contact_point = BNode()
        self.g.add((agent_ref, CV.contactPoint, contact_point))
        self.g.add((contact_point, RDF.type, CV.ContactPoint))
        for email in emails:
            self.g.add((contact_point, CV.email, Literal(self._without_mailto(email))))
        for page in pages:
            target = self._iri_or_warn(page, f"the contact page of {agent_ref}")
            if target is not None:
                self.g.add((contact_point, CV.contactPage, target))
        for telephone in telephones:
            self.g.add((contact_point, CV.telephone, Literal(telephone)))
        self._add_temporal_entities(contact_point, CV.openingHours, hours)
        self._add_temporal_entities(contact_point, CV.specialOpeningHoursSpecification, special_hours)

    def _write_publisher_note(self, agent_ref, note):
        """R8 allows one dct:description on an agent: the one in the default language, else the first by language."""
        notes = note.items() if isinstance(note, dict) else [(None, text) for text in self._as_list(note)]
        notes = sorted(((lang, text) for lang, text in notes if text), key=lambda item: (item[0] != self._default_lang, item[0] or ""))
        if not notes:
            return
        lang, text = notes[0]
        self.g.add((agent_ref, DCT.description, Literal(text, lang=lang or None)))
        if len(notes) > 1:
            log.warning(
                "the publisher note of %s has %d languages but R8 allows one dct:description; only %r is written",
                agent_ref,
                len(notes),
                lang,
            )

    # --- opening hours -------------------------------------------------------------------

    def _temporal_entities(self, subject, predicate, frequencies_are_a_list=True):
        """time:TemporalEntity: a description per language (dct:description) and one or more cv:frequency."""
        entities = []
        for node in self.g.objects(subject, predicate):
            entity = {}
            descriptions = {
                lang: text
                for lang, text in self._object_value(node, DCT.description, multilingual=True).items()
                if text
            }
            if descriptions:
                entity["description_translated"] = descriptions
            frequencies = sorted({str(value) for value in self.g.objects(node, CV.frequency)})
            if frequencies and frequencies_are_a_list:
                entity["frequency"] = frequencies
            elif frequencies:
                entity["frequency"] = frequencies[0]
                if len(frequencies) > 1:
                    log.warning(
                        "%s has %d cv:frequency but the loaded schema holds one; only the first is kept",
                        node,
                        len(frequencies),
                    )
            if entity:
                entities.append(entity)
        return entities

    def _frequency_is_list(self, hours_key):
        """Whether the loaded schema holds several frequencies in the (special) opening hours of an agent."""
        hours = subfield(self._schema_field("publisher"), hours_key)
        return subfield_is_multiple_text(hours, "frequency", default=True)

    def _add_temporal_entities(self, subject, predicate, entities):
        for entity in entities:
            descriptions = entity.get("description_translated")
            frequencies = self._strings(entity.get("frequency"))
            if not (descriptions or frequencies):
                continue
            if not descriptions:
                log.warning("opening hours of %s have no description but R8 requires one dct:description", subject)
            node = BNode()
            self.g.add((subject, predicate, node))
            self.g.add((node, RDF.type, TIME.TemporalEntity))
            for lang, text in (descriptions or {}).items():
                if text:
                    self.g.add((node, DCT.description, Literal(text, lang=lang or None)))
            for frequency in frequencies:
                target = self._iri_or_warn(frequency, f"the frequency of the opening hours of {subject}")
                if target is not None:
                    self.g.add((node, CV.frequency, target))
                    self.g.add((target, RDF.type, DCT.Frequency))

    # --- distributions and their data services -------------------------------------------

    def _access_service_node(self, service):
        if service.get("uri"):
            return CleanedURIRef(service["uri"])
        if service.get("access_service_ref"):
            return BNode(service["access_service_ref"])
        return None

    def _service_field_is_multilingual(self, key):
        """Whether the loaded schema holds a text per language in this subfield of a data service."""
        field = next(
            (f for f in (self._schema_resource_field("access_services") or {}).get("repeating_subfields", [])
             if f.get("field_name") == key),
            None,
        )
        return bool(field) and "fluent" in f"{field.get('preset', '')} {field.get('validators', '')}"

    def _parse_access_service_details(self, dataset_dict):
        """Reads the documentation of each data service, and its title, description and endpoint description per language."""
        multilingual = [(key, predicate) for key, predicate in MULTILINGUAL_SERVICE_FIELDS if self._service_field_is_multilingual(key)]
        for resource_dict in dataset_dict.get("resources", []):
            services = resource_dict.get("access_services")
            is_json = isinstance(services, str)
            services = self._as_list_of_dicts(services)
            found = False
            for service in services:
                node = self._access_service_node(service)
                if node is None:
                    continue
                documentation = self._object_value_list(node, FOAF.page)
                if documentation:
                    service["documentation"] = documentation
                    found = True
                for key, predicate in multilingual:
                    service.pop(key, None)
                    texts = self._translated(node, predicate)
                    if texts:
                        service[key] = texts
                    found = True
                for key, predicate in MULTILINGUAL_SERVICE_FIELDS:
                    if (key, predicate) in multilingual:
                        continue
                    values = sorted({text for text in self._object_value_list(node, predicate) if text})
                    if len(values) > 1:
                        service[key] = values[0]
                        found = True
            if found and is_json:
                resource_dict["access_services"] = json.dumps(services)

    # --- the checksum of a distribution: an entity with an algorithm and a value ---------------

    def _checksum_is_an_entity(self):
        """Whether the schema has a ``checksum`` entity (R8) rather than the plain ``hash`` and ``hash_algorithm`` fields."""
        return bool(self._schema_resource_field("checksum"))

    @staticmethod
    def _normalise_checksum(value):
        """The checksum value as lower-case hex, when only its notation has to change; else None.

        ``sha256:AB12``, ``AB:12`` and `` ab12 `` are all ``ab12``. Anything that is not an even number of
        hex digits after that (base64, odd length, other characters) is not ``xsd:hexBinary``.
        """
        text = "".join(str(value).split())
        if HEX_WITH_COLONS.match(text):
            text = text.replace(":", "")
        else:
            prefix, _, rest = text.partition(":")
            if rest and ALGORITHM_PREFIX.match(prefix) and not HEX_DIGITS.match(prefix):
                text = rest
        return text.lower() if HEX_BINARY.match(text) else None

    @staticmethod
    def _checksum_algorithm_of_the_prefix(value):
        """The SPDX algorithm IRI that the prefix of a value such as ``sha256:AB12`` names, else None.

        Without ``spdx:algorithm`` the prefix is the only trace of the algorithm; the normalisation of the value
        drops it, so it is kept here. A prefix that is not an SPDX algorithm gives None.
        """
        text = "".join(str(value).split())
        prefix, _, rest = text.partition(":")
        if not rest or HEX_WITH_COLONS.match(text) or HEX_DIGITS.match(prefix) or not ALGORITHM_PREFIX.match(prefix):
            return None
        lowered = prefix.lower()
        for candidate in (lowered, lowered.replace("-", "_"), lowered.replace("-", "")):
            if candidate in SPDX_CHECKSUM_ALGORITHMS:
                return f"{SPDX}checksumAlgorithm_{candidate}"
        return None

    def _parse_checksums(self, dataset_dict, dataset_ref=None):
        """``spdx:Checksum`` (0..1): the algorithm (an SPDX member) and the value, kept in ``checksum``.

        A value that is not hexadecimal is kept as it is, with a warning: the strict check is made on write.
        """
        if not self._checksum_is_an_entity():
            return
        for resource_dict in dataset_dict.get("resources", []):
            nodes = list(self.g.objects(URIRef(resource_dict["distribution_ref"]), SPDX.checksum)) if resource_dict.get("distribution_ref") else []
            if len(nodes) > 1:
                log.warning(
                    "%s has %d spdx:checksum nodes but R8 allows one; only the last read is kept",
                    resource_dict.get("uri"),
                    len(nodes),
                )
            algorithm = str(resource_dict.pop("hash_algorithm", "") or "")
            value = str(resource_dict.pop("hash", "") or "").strip()
            if value:
                normalised = self._normalise_checksum(value)
                if normalised is None:
                    log.warning(
                        "the checksum value %r of %s is not hexadecimal (xsd:hexBinary); it is kept as it is",
                        value,
                        resource_dict.get("uri"),
                    )
                else:
                    if normalised != value:
                        log.warning(
                            "the checksum value %r of %s is written %r: only its notation changed (xsd:hexBinary)",
                            value,
                            resource_dict.get("uri"),
                            normalised,
                        )
                        prefix_algorithm = self._checksum_algorithm_of_the_prefix(value)
                        if prefix_algorithm and not algorithm:
                            algorithm = prefix_algorithm
                            log.warning(
                                "%s has no spdx:algorithm: the prefix of the checksum value %r names %s",
                                resource_dict.get("uri"),
                                value,
                                prefix_algorithm,
                            )
                    value = normalised
            checksum = {}
            self._put(checksum, "algorithm", algorithm)
            self._put(checksum, "checksum_value", value)
            if checksum:
                resource_dict["checksum"] = [checksum]

    def _checksum_for_the_shared_writer(self, resource_dict):
        """The shared writer writes ``hash`` and ``hash_algorithm`` as an ``spdx:Checksum``; the value is lower case."""
        checksums = self._as_list_of_dicts(resource_dict.get("checksum")) or [{}]
        checksum = checksums[0]
        if len(checksums) > 1:
            log.warning(
                "%s has %d checksums but R8 allows one; only the first is written", resource_dict.get("uri"), len(checksums)
            )
        value = str(checksum.get("checksum_value") or "").strip()
        if value:
            normalised = self._normalise_checksum(value)
            if normalised is None:
                log.warning(
                    "the checksum value %r of %s is not hexadecimal (xsd:hexBinary); the checksum is not written",
                    value,
                    resource_dict.get("uri"),
                )
            value = normalised or ""
        resource_dict["hash"] = value
        resource_dict["hash_algorithm"] = checksum.get("algorithm") or ""

    def _distribution_field_is_list(self, key):
        """Whether the loaded schema holds several values in this resource field. A field it lacks holds one."""
        field = self._schema_resource_field(key)
        if not field:
            return False
        if key == "rights":
            return bool(field.get("repeating_subfields"))
        return is_multiple_text(field)

    def _resource_for_the_shared_writer(self, resource_dict):
        """The shared writer writes one access URL and download URL and one rights statement; the others are added after it."""
        resource_dict = dict(resource_dict)
        for key, _ in LISTABLE_DISTRIBUTION:
            values = self._strings(resource_dict.get(key))
            usable = [value for value in values if IRI_SCHEME.match(value)]
            if self._distribution_field_is_list(key):
                # the others are written, and the ones without a scheme reported, by _add_distribution_lists
                resource_dict[key] = usable[0] if usable else ""
            elif values:
                # the shared writer writes the value as an IRI whatever it is: a text without a scheme would be relative
                for value in values:
                    if value not in usable:
                        log.warning("%s %r is not an IRI (it has no scheme); it is not written", key, value)
                resource_dict[key] = usable[0] if usable else ""
        if self._distribution_field_is_list("rights"):
            resource_dict["rights"] = None
        if self._checksum_is_an_entity():
            self._checksum_for_the_shared_writer(resource_dict)
        return resource_dict

    def _parse_distribution_lists(self, dataset_dict, dataset_ref):
        for distribution_ref in self._distributions(dataset_ref):
            for resource_dict in dataset_dict.get("resources", []):
                if resource_dict.get("distribution_ref") != str(distribution_ref):
                    continue
                for key, predicate in LISTABLE_DISTRIBUTION:
                    if not self._distribution_field_is_list(key):
                        continue
                    resource_dict.pop(key, None)
                    values = sorted({text for text in self._object_value_list(distribution_ref, predicate) if text})
                    if values:
                        resource_dict[key] = values
                if self._distribution_field_is_list("rights"):
                    resource_dict.pop("rights", None)
                    statements = self._rights_statements(distribution_ref)
                    if statements:
                        resource_dict["rights"] = statements

    def _rights_statements(self, distribution_ref):
        """Every ``dct:rights`` as an IRI (when it has one) and its label in each language, in a stable order."""
        statements = []
        for node in self.g.objects(distribution_ref, DCT.rights):
            statement = {}
            if isinstance(node, Literal):
                statement["label_translated"] = {getattr(node, "language", None) or self._default_lang: str(node)}
            else:
                if isinstance(node, URIRef):
                    statement["uri"] = str(node)
                labels = self._translated(node, RDFS.label)
                if labels:
                    statement["label_translated"] = labels
            if statement:
                statements.append(statement)
        return sorted(statements, key=lambda statement: json.dumps(statement, sort_keys=True))

    def _add_distribution_lists(self, distribution_ref, resource_dict):
        for key, predicate in LISTABLE_DISTRIBUTION:
            if self._distribution_field_is_list(key):
                for value in self._strings(resource_dict.get(key)):
                    target = self._iri_or_warn(value, f"{key} of {distribution_ref}")
                    if target is not None:
                        self.g.add((distribution_ref, predicate, target))
                        self.g.add((target, RDF.type, RDFS.Resource))
        if not self._distribution_field_is_list("rights"):
            return
        for statement in self._as_list_of_dicts(resource_dict.get("rights")):
            labels = statement.get("label_translated")
            if isinstance(labels, str):
                try:
                    labels = json.loads(labels)
                except ValueError:
                    log.warning("the rights label %r of %s is not JSON; it is not written", labels, distribution_ref)
                    labels = {}
            uri = statement.get("uri")
            if uri and not IRI_SCHEME.match(uri):
                log.warning("the rights uri %r of %s is not an IRI; it is not written", uri, distribution_ref)
                uri = None
            if not uri and not labels:
                continue
            node = CleanedURIRef(uri) if uri else BNode()
            self.g.add((distribution_ref, DCT.rights, node))
            self.g.add((node, RDF.type, DCT.RightsStatement))
            self._add_translated(node, RDFS.label, labels)

    # --- the policy of a distribution ----------------------------------------------------

    def _parse_has_policy(self, dataset_dict, dataset_ref):
        """``odrl:hasPolicy`` (0..1) of a distribution, kept as the IRI of the policy.

        The policy itself (its permissions and prohibitions) is not modelled; a policy that is a
        blank node has no IRI to keep, so it is dropped with a warning.
        """
        for distribution_ref in self._distributions(dataset_ref):
            policies = list(self.g.objects(distribution_ref, ODRL.hasPolicy))
            iris = sorted(str(policy) for policy in policies if isinstance(policy, URIRef))
            if len(iris) < len(policies):
                log.warning(
                    "%s has an odrl:hasPolicy that is a blank node; only a policy with an IRI is kept",
                    distribution_ref,
                )
            if len(iris) > 1:
                log.warning(
                    "%s has %d odrl:hasPolicy values but R8 allows one; only the first is kept",
                    distribution_ref,
                    len(iris),
                )
            if not iris:
                continue
            for resource_dict in dataset_dict.get("resources", []):
                if resource_dict.get("distribution_ref") == str(distribution_ref):
                    resource_dict["has_policy"] = iris[0]

    @staticmethod
    def _drop_what_is_not_an_r8_distribution_property(dataset_dict):
        """The HealthDCAT-AP parse reads a retention period of a distribution; R8 has it on the dataset only.

        ``distribution_ref`` stays: it is how a profile chained after this one finds the node of a resource.
        """
        for resource_dict in dataset_dict.get("resources", []):
            resource_dict.pop("retention_period", None)

    def _remove_distribution_retention_period(self, distribution_ref):
        for period in list(self.g.objects(distribution_ref, HEALTHDCATAP.retentionPeriod)):
            if isinstance(period, BNode):
                self.g.remove((period, None, None))
        self.g.remove((distribution_ref, HEALTHDCATAP.retentionPeriod, None))

    def _graph_from_resource(self, resource_dict):
        distribution_ref = CleanedURIRef(resource_uri(resource_dict))
        self._remove_distribution_retention_period(distribution_ref)
        self._add_distribution_lists(distribution_ref, resource_dict)
        policy = self._first_value(resource_dict.get("has_policy"))
        if policy:
            if IRI_SCHEME.match(policy):
                self.g.add((distribution_ref, ODRL.hasPolicy, CleanedURIRef(policy)))
            else:
                log.warning("has_policy %r of %s is not an IRI; it is not written", policy, distribution_ref)
        self._write_literals_as_nodes(distribution_ref, DCT["format"], DCT.MediaTypeOrExtent)
        self._write_literals_as_nodes(distribution_ref, DCAT.mediaType, DCT.MediaType)

        for service in self._as_list_of_dicts(resource_dict.get("access_services")):
            node = self._access_service_node(service)
            if node is None:
                continue
            for page in self._as_list(service.get("documentation")):
                target = self._iri_or_warn(page, f"the documentation of the data service {node}")
                if target is not None:
                    self.g.add((node, FOAF.page, target))
            self._tidy_the_texts_of_a_service(node)
            for value in list(self.g.objects(node, DCT.accessRights)):
                if isinstance(value, URIRef):
                    self.g.add((value, RDF.type, DCT.RightsStatement))
                else:
                    self.g.remove((node, DCT.accessRights, value))
                    statement = BNode()
                    self.g.add((node, DCT.accessRights, statement))
                    self.g.add((statement, RDF.type, DCT.RightsStatement))
                    self.g.add((statement, RDFS.label, value))

    def _tidy_the_texts_of_a_service(self, node):
        """A language left empty is not written, and an endpoint description that is an IRI stays an IRI."""
        for _, predicate in MULTILINGUAL_SERVICE_FIELDS:
            for value in list(self.g.objects(node, predicate)):
                if not isinstance(value, Literal):
                    continue
                text = str(value).strip()
                if not text:
                    self.g.remove((node, predicate, value))
                elif predicate == DCAT.endpointDescription and IRI_ONLY.match(text):
                    self.g.remove((node, predicate, value))
                    target = CleanedURIRef(text)
                    self.g.add((node, predicate, target))
                    self.g.add((target, RDF.type, RDFS.Resource))

    def _write_literals_as_nodes(self, subject, predicate, rdf_class):
        """R8 wants an IRI or a blank node for a format or media type, not the plain text CKAN keeps."""
        for value in list(self.g.objects(subject, predicate)):
            if isinstance(value, Literal):
                self.g.remove((subject, predicate, value))
                node = BNode()
                self.g.add((subject, predicate, node))
                self.g.add((node, RDF.type, rdf_class))
                self.g.add((node, RDFS.label, value))

    def _warn_about_dropped_values_of_distributions(self, dataset_dict, dataset_ref):
        for distribution_ref in self._distributions(dataset_ref):
            resource_dict = next(
                (r for r in dataset_dict.get("resources", []) if r.get("distribution_ref") == str(distribution_ref)), None
            )
            for predicate, field in (
                (DCAT.accessURL, "access_url"),
                (DCAT.downloadURL, "download_url"),
                (DCT.rights, "rights"),
            ):
                if not self._distribution_field_is_list(field):
                    values = self._warn_about_dropped_values(distribution_ref, predicate, f"resources.{field}")
                    if resource_dict is not None and len(values) > 1:
                        resource_dict[field] = self._value_of(sorted(self.g.objects(distribution_ref, predicate), key=str)[0])
            for service_ref in self.g.objects(distribution_ref, DCAT.accessService):
                for key, predicate in MULTILINGUAL_SERVICE_FIELDS:
                    if not self._service_field_is_multilingual(key):
                        self._warn_about_dropped_values(service_ref, predicate, f"access_services.{key}")
        for relation_ref in self.g.objects(dataset_ref, DCAT.qualifiedRelation):
            for predicate, field in ((DCAT.hadRole, "role"), (DCT.relation, "relation")):
                if not self._relationship_subfield_is_list(field):
                    self._warn_about_dropped_values(relation_ref, predicate, f"qualified_relation.{field}")

    def _drop_what_the_schema_has_no_subfield_for(self, dataset_dict, dataset_ref=None):
        """Drops the subfields that the loaded schema does not define, so the parsed dataset validates against it.

        What an agent holds that the schema has no subfield for is reported with the dataset and the agent,
        whatever the subfield: a narrow agent (a name and a type) would otherwise lose the e-mail, contact page,
        identifier or country that a source sends without a trace.
        """
        if not self._dataset_schema:
            return

        self._drop_from_the_agents(dataset_dict, dataset_ref)

        known = self._subfields(self._schema_resource_field("access_services"))
        for resource_dict in dataset_dict.get("resources", []):
            self._drop_from_the_access_services(resource_dict, known)

        self._drop_from_the_activities(dataset_dict)

    @classmethod
    def _holds_a_value(cls, value):
        """A text, or a list or a language map with at least one text: the parser gives ``{"en": ""}`` for nothing."""
        if isinstance(value, dict):
            return any(cls._holds_a_value(item) for item in value.values())
        if isinstance(value, (list, tuple)):
            return any(cls._holds_a_value(item) for item in value)
        return bool(value)

    def _drop_from_the_agents(self, dataset_dict, dataset_ref):
        for key in CHECKED_AGENT_FIELDS:
            known = self._subfields(self._schema_field(key))
            for agent in self._as_list_of_dicts(dataset_dict.get(key)):
                for subfield in [name for name in agent if name not in known]:
                    if not known and subfield not in CONTACT_POINT_SUBFIELDS:
                        continue  # the schema has no such agent field at all: nothing to compare with
                    if self._holds_a_value(agent.pop(subfield, None)):
                        log.warning(
                            "%s: the %s %s has %s but the schema has no such subfield; it is not imported",
                            dataset_ref or "dataset",
                            key,
                            agent.get("uri") or agent.get("name") or "(unnamed)",
                            subfield,
                        )

    def _drop_from_the_activities(self, dataset_dict):
        """The R8 Activity has no prov:wasAssociatedWith, which the shared parse reads into each activity."""
        known = self._subfields(self._schema_field("was_generated_by"))
        if not known:
            return
        activities = dataset_dict.get("was_generated_by")
        is_json = isinstance(activities, str)
        activities = self._as_list_of_dicts(activities)
        changed = False
        for activity in activities:
            changed |= self._drop_the_structures_the_schema_has_no_subfield_for(activity, known, "activity")
        if changed and is_json:
            dataset_dict["was_generated_by"] = json.dumps(activities)

    def _drop_from_the_access_services(self, resource_dict, known):
        services = resource_dict.get("access_services")
        is_json = isinstance(services, str)
        services = self._as_list_of_dicts(services)
        changed = False
        for service in services:
            if "documentation" not in known and "documentation" in service:
                service.pop("documentation")
                log.warning(
                    "data service %s has documentation but the schema has no such subfield; it is not imported",
                    service.get("uri") or service.get("access_service_ref") or "(unnamed)",
                )
                changed = True
            if known:
                changed |= self._drop_the_structures_the_schema_has_no_subfield_for(service, known, "data service")
        if changed and is_json:
            resource_dict["access_services"] = json.dumps(services)

    def _drop_the_structures_the_schema_has_no_subfield_for(self, item, known, what):
        """Drops what CKAN would refuse: a property of a data service or an activity that the schema has no
        subfield for and that holds dicts, such as the dct:creator of a data service or the prov:wasAssociatedWith
        of an activity, which R8 does not have.

        CKAN files an unknown plain value under the extras of the item and accepts it. An unknown list of dicts has
        no place to go, is reported as junk and fails the whole dataset. The plain values are left alone:
        ``access_service_ref`` is how a data service finds its node when the dataset is written again.
        """
        dropped = False
        for key in [k for k in item if k not in known]:
            value = item[key]
            if isinstance(value, dict) or (isinstance(value, list) and any(isinstance(v, dict) for v in value)):
                log.warning(
                    "%s %s has %s but the schema has no such subfield; it is not imported",
                    what,
                    item.get("uri") or item.get("access_service_ref") or "(unnamed)",
                    key,
                )
                del item[key]
                dropped = True
        return dropped

    # --- contact points: one contact page ------------------------------------------------

    def _contact_url_is_single(self):
        """R8's vcard:Kind has at most one vcard:hasURL, so the url of a contact is one value.

        A schema that lists several URLs for a contact keeps its list.
        """
        return not subfield_is_multiple_text(self._schema_field("contact"), "url", default=False)

    def _single_contact_url(self, contact):
        urls = self._strings(contact.get("url"))
        if len(urls) > 1:
            log.warning(
                "contact %s has %d URLs but R8 allows one vcard:hasURL; only the first is kept",
                contact.get("uri") or contact.get("email") or "(unnamed)",
                len(urls),
            )
        return urls[0] if urls else ""

    def _make_contact_urls_single(self, dataset_dict):
        if not self._contact_url_is_single():
            return

        contacts = self._as_list_of_dicts(dataset_dict.get("contact"))
        for resource_dict in dataset_dict.get("resources", []):
            for service in self._as_list_of_dicts(resource_dict.get("access_services")):
                contacts.extend(self._as_list_of_dicts(service.get("contact")))

        for contact in contacts:
            if "url" in contact:
                contact["url"] = self._single_contact_url(contact)

    def _add_contact_to_graph(self, subject, predicate, contact):
        """Writes a contact, collapsing its url list to one value when the schema holds one."""
        if isinstance(contact, dict) and "url" in contact and self._contact_url_is_single():
            contact = {**contact, "url": self._single_contact_url(contact)}
        super()._add_contact_to_graph(subject, predicate, contact)

    def _match_the_contact_subfields_to_the_schema(self, agent):
        """The flat vcard and foaf terms give a plain string; the schema may want a list, or one value."""
        for key in ("email", "url", "telephone"):
            value = agent.get(key)
            if not value:
                continue
            values = self._strings(value)
            if not values:
                agent.pop(key, None)
                continue
            agent[key] = values if self._agent_subfield_is_list(key) else values[0]

    def _agent_subfield_is_list(self, subfield):
        """Whether the loaded schema holds several values in this subfield of the agents (R8 does)."""
        return subfield_is_multiple_text(self._schema_field("publisher"), subfield, default=True)

    # --- landing page and type: 0..* ---------------------------------------------------------

    def _dataset_field_is_list(self, field_name):
        """Whether the loaded schema holds several values in this dataset field. A field it lacks holds one."""
        field = self._schema_field(field_name)
        if not field:
            return False
        return is_multiple_text(field)

    def _read_the_listed_fields(self, dataset_dict, dataset_ref):
        for key, predicate in LISTABLE:
            if not self._dataset_field_is_list(key):
                continue
            values = sorted({text for text in self._object_value_list(dataset_ref, predicate) if text})
            dataset_dict["extras"] = [e for e in dataset_dict.get("extras", []) if e.get("key") != key]
            dataset_dict.pop(key, None)
            if values:
                dataset_dict[key] = values

    def _add_the_listed_fields(self, dataset_ref, dataset_dict, listed):
        """Writes every landing page and type, which the shared writer does not get."""
        for key, predicate in LISTABLE:
            if key not in listed:
                continue
            for value in self._strings(dataset_dict.get(key)):
                if key == "url":
                    target = self._iri_or_warn(value, f"the landing page of {dataset_ref}")
                    if target is not None:
                        self.g.add((dataset_ref, predicate, target))
                        self.g.add((target, RDF.type, FOAF.Document))
                else:
                    self.g.add((dataset_ref, predicate, URIRefOrLiteral(value)))

    # --- qualified attributions: an agent and one or more roles --------------------------

    def _parse_qualified_attributions(self, dataset_ref):
        attributions = []
        for node in self.g.objects(dataset_ref, PROV.qualifiedAttribution):
            roles = sorted({text for text in self._object_value_list(node, DCAT.hadRole) if text})
            agents = self._agents_details(node, PROV.agent)
            if not roles and not agents:
                continue
            if self._subfield_is_list("qualified_attribution", "role"):
                role = roles
            else:
                role = roles[0] if roles else ""
                if len(roles) > 1:
                    log.warning(
                        "%s has %d dcat:hadRole but qualified_attribution.role holds one; only the first is kept",
                        node,
                        len(roles),
                    )
            attributions.append({"role": role, "agent": agents})
        return attributions

    def _add_qualified_attributions(self, dataset_ref, dataset_dict):
        """The shared writer takes one role per attribution; R8 allows one or more (dcat:hadRole)."""
        for attribution in self._as_list_of_dicts(dataset_dict.get("qualified_attribution")):
            roles = self._strings(attribution.get("role"))
            agents = [a for a in self._as_list(attribution.get("agent")) if a]
            if not roles and not agents:
                continue
            node = BNode()
            self.g.add((dataset_ref, PROV.qualifiedAttribution, node))
            self.g.add((node, RDF.type, PROV.Attribution))
            for agent in agents:
                if isinstance(agent, dict):
                    self._add_agent_to_graph(node, PROV.agent, agent)
                elif isinstance(agent, str):
                    target = self._iri_or_warn(agent, f"the agent of an attribution of {dataset_ref}")
                    if target is not None:
                        self.g.add((node, PROV.agent, target))
            for role in roles:
                target = URIRefOrLiteral(role)
                self.g.add((node, DCAT.hadRole, target))
                if isinstance(target, URIRef):
                    self.g.add((target, RDF.type, DCAT.Role))

    # --- text per language: every value is kept --------------------------------------------

    def _object_value_multilingual(self, subject, predicate):
        """As the shared one, but values in the same language are no longer left to the order of the graph.

        ``dct:provenance`` and ``dcat:endpointDescription`` are statements (0..n) and their CKAN field holds one
        text per language, so their values in one language are joined, sorted, with a blank line: none of them is
        lost. For every other property (a title, a description) the
        first value by sort order is kept and the others are reported, as for ``SINGLE_VALUED``: joining would
        publish a value that nobody wrote.
        """
        found = {}
        for value in self.g.objects(subject, predicate):
            if isinstance(value, Literal):
                texts = [value]
            else:
                texts = list(self.g.objects(value, RDFS.label))
                if not texts and isinstance(value, BNode):
                    # The id of a blank node says nothing to a reader: its text, or nothing
                    text = self._blank_node_text(value)
                    texts = [Literal(text)] if text else []
                elif not texts:
                    texts = [value]
            for text in texts:
                lang = getattr(text, "language", None) or self._default_lang
                found.setdefault(lang, set()).add(str(text))

        out = {}
        for lang, texts in found.items():
            ordered = sorted(texts)
            if len(ordered) > 1 and predicate in JOINED_PREDICATES:
                log.warning("%s has %d values in language %r for %s; they are joined", subject, len(ordered), lang, predicate)
                out[lang] = "\n\n".join(ordered)
                continue
            if len(ordered) > 1:
                log.warning(
                    "%s has %d values in language %r for %s but the field holds one; only the first is kept (%r), dropped: %s",
                    subject,
                    len(ordered),
                    lang,
                    predicate,
                    ordered[0],
                    ", ".join(repr(text) for text in ordered[1:]),
                )
            out[lang] = ordered[0]
        for lang in self._form_languages or []:
            out.setdefault(lang, "")
        return out

    # --- qualified relations: role and relation are 1..n ---------------------------------

    RELATIONSHIP_SUBFIELDS = (("relation", DCT.relation, RDFS.Resource), ("role", DCAT.hadRole, DCAT.Role))

    def _relationship_subfield_is_list(self, subfield):
        """Whether the loaded schema holds several values in this subfield of qualified_relation (R8 does)."""
        return self._subfield_is_list("qualified_relation", subfield)

    def _subfield_is_list(self, field_name, subfield):
        return subfield_is_multiple_text(self._schema_field(field_name), subfield, default=True)

    def _relationship_details(self, subject, predicate):
        """A dcat:Relationship has one or more dct:relation and dcat:hadRole in R8.

        A subfield that the loaded schema holds one value in keeps the first value, with a warning
        for the dropped values.
        """
        relations = []
        for node in self.g.objects(subject, predicate):
            details = {"uri": str(node) if isinstance(node, URIRef) else ""}
            for key, rdf_predicate, _class in self.RELATIONSHIP_SUBFIELDS:
                if self._relationship_subfield_is_list(key):
                    details[key] = sorted(set(self._object_value_list(node, rdf_predicate)))
                else:
                    values = sorted({text for text in self._object_value_list(node, rdf_predicate) if text})
                    details[key] = values[0] if values else ""
            relations.append(details)
        return relations

    def _add_relationship(self, dataset_ref, dataset_dict, relation_key, rdf_predicate):
        """Writes every relation and role of each relationship."""
        for relation in self._as_list_of_dicts(dataset_dict.get(relation_key)):
            if not any(relation.values()):
                continue
            node = CleanedURIRef(relation["uri"]) if relation.get("uri") else BNode()
            self.g.add((node, RDF.type, DCAT.Relationship))
            self.g.add((dataset_ref, rdf_predicate, node))
            for key, rdf_property, _class in self.RELATIONSHIP_SUBFIELDS:
                for value in self._strings(relation.get(key)):
                    target = URIRefOrLiteral(value)
                    self.g.add((node, rdf_property, target))
                    if isinstance(target, URIRef):
                        self.g.add((target, RDF.type, _class))
