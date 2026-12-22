import json
import logging
import re
from collections import defaultdict

from rdflib import DCAT, FOAF, PROV, RDF, RDFS, XSD, BNode, Literal, URIRef
from rdflib.namespace import DCTERMS as DCT
from rdflib.namespace import SKOS, Namespace

from ckanext.dcat.profiles.base import ADMS, CleanedURIRef, URIRefOrLiteral
from ckanext.dcat.profiles.euro_health_dcat_ap import (
    HEALTHDCATAP,
    EuropeanHealthDCATAPProfile,
)
from ckanext.dcat.profiles.health_rdf_helpers import LISTABLE, HealthRDFHelpers

log = logging.getLogger(__name__)

IRI_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_ZONE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")

EDAM = Namespace("http://edamontology.org/")
SCHEMA = Namespace("https://schema.org/")
HRI = Namespace("https://w3id.org/health-ri/metadata-vocabulary#")

namespaces = {"edam": EDAM, "schema": SCHEMA, "hri": HRI}

# The properties that Health-RI v2.1.0 adds to the dataset, all IRIs (0..*): CKAN field and predicate
IRI_LISTS = (
    ("has_topic", EDAM.has_topic),
    ("measurement_technique", SCHEMA.measurementTechnique),
    ("health_condition_of_interest", HRI.healthConditionOfInterest),
    ("anatomical_location_covered", HRI.anatomicalLocationCovered),
)

# The Health-RI model writes the note and the type of an agent in lower case, where the HealthDCAT-AP profile
# (healthdcatap:publisherNote) uses camel case. Both are read; the model's are written.
PUBLISHER_NOTE = HEALTHDCATAP.publishernote
PUBLISHER_TYPE = HEALTHDCATAP.publishertype

# Dataset fields of the other models that the HealthDCAT-AP profile reads and the Health-RI model does not have. The
# parsed dataset keeps one only when the loaded schema has a field for it, so it validates against the schema.
FIELDS_OF_OTHER_MODELS = ("trusted_data_holder", "health_category", "hdab", "publisher_note", "publisher_type")


class HealthRIV21Profile(HealthRDFHelpers, EuropeanHealthDCATAPProfile):
    """
    A profile implementing the Health-RI metadata model, version 2.1.0.

    https://github.com/Health-RI/health-ri-metadata/tree/v2.1.0

    The model grew out of HealthDCAT-AP, so this profile builds on the HealthDCAT-AP profile and adds what the
    model adds: the domain of the data, the measurement technique, the health condition of interest, the
    anatomical location covered, the alternative title per language, the provenance statements and the variables.
    It differs from it on the agents (the note and the type are in lower case), the quality certificate
    (``dqv:QualityCertificate``) and the cardinality of a few properties, which follow the loaded schema.
    """

    # --- the dataset ---------------------------------------------------------------------

    def _distributions(self, dataset):
        """A distribution, sample or analytics node that nothing describes is a reference, not a resource.

        The reference stays in ``sample`` and ``analytics``; it is not made an empty resource that would be
        written back as a ``dcat:Distribution`` without the properties the model requires.
        """
        for distribution in super()._distributions(dataset):
            if isinstance(distribution, BNode) or any(self.g.predicate_objects(distribution)):
                yield distribution

    def parse_dataset(self, dataset_dict, dataset_ref):
        dataset_dict = super().parse_dataset(dataset_dict, dataset_ref)

        self._drop_the_fields_of_other_models(dataset_dict)

        for key, predicate in IRI_LISTS:
            values = sorted({str(value) for value in self.g.objects(dataset_ref, predicate)})
            if values:
                dataset_dict[key] = values

        variables = self._parse_variables(dataset_ref)
        if variables:
            dataset_dict["variables"] = variables

        self._read_alternative_titles(dataset_dict, dataset_ref)
        self._read_provenance(dataset_dict, dataset_ref)
        self._read_the_status(dataset_dict, dataset_ref)
        self._read_the_activities(dataset_dict, dataset_ref)
        self._read_the_other_identifiers(dataset_dict, dataset_ref)
        self._read_the_listed_fields(dataset_dict, dataset_ref)
        self._read_the_geographical_coverage(dataset_dict, dataset_ref)
        self._parse_access_service_details(dataset_dict)

        return dataset_dict

    def graph_from_dataset(self, dataset_dict, dataset_ref):
        listed = {key: None for key, _ in LISTABLE if self._dataset_field_is_list(key)}
        # What this profile writes itself is kept from the shared writer, which has another shape for it
        shared = {**dataset_dict, **listed, "was_generated_by": []}
        if self._provenance_is_a_list():
            shared.pop("provenance", None)
        if self._other_identifier_is_an_entity():
            shared.pop("alternate_identifier", None)
        super().graph_from_dataset(shared, dataset_ref)
        for prefix, namespace in namespaces.items():
            self.g.bind(prefix, namespace)

        self._add_the_listed_fields(dataset_ref, dataset_dict, listed)

        for key, predicate in IRI_LISTS:
            for value in self._strings(dataset_dict.get(key)):
                self.g.add((dataset_ref, predicate, CleanedURIRef(value)))

        self._add_variables(dataset_ref, self._get_dict_value(dataset_dict, "variables"))
        self._add_the_status(dataset_ref, dataset_dict)
        self._add_the_activities(dataset_ref, dataset_dict)
        if self._other_identifier_is_an_entity():
            self._add_the_other_identifiers(dataset_ref, dataset_dict.get("alternate_identifier"))
        self._add_alternative_titles(dataset_ref, dataset_dict)
        if self._provenance_is_a_list():
            self._add_provenance(dataset_ref, dataset_dict.get("provenance"))
        self._write_quality_annotations_as_certificates(dataset_ref)
        self._add_the_service_identifiers(dataset_dict)
        self._write_what_the_model_types_differently(dataset_ref, dataset_dict)

    def _read_the_geographical_coverage(self, dataset_dict, dataset_ref):
        """The geographical coverage (``dct:spatial``) is an IRI in the model: a place of the EU authority lists,
        GeoNames or CBS. A geometry, a bounding box, a centroid or a plain text is not read."""
        places = sorted({str(place) for place in self.g.objects(dataset_ref, DCT.spatial) if isinstance(place, URIRef)})
        self._replace_field(dataset_dict, "spatial_coverage", [{"uri": place} for place in places])

    @staticmethod
    def _replace_field(dataset_dict, key, value):
        """Set a field that the shared parse may have put at the top or in the extras of the dataset."""
        dataset_dict["extras"] = [e for e in dataset_dict.get("extras", []) if e.get("key") != key]
        dataset_dict.pop(key, None)
        if value:
            dataset_dict[key] = value

    def _drop_the_fields_of_other_models(self, dataset_dict):
        if not self._dataset_schema:
            return
        for key in FIELDS_OF_OTHER_MODELS:
            if not self._schema_field(key):
                self._replace_field(dataset_dict, key, None)

    # --- the alternative title: one per language -----------------------------------------

    def _alternative_title_is_per_language(self):
        return "alternative_title" in set(self._multilingual_dataset_fields())

    def _read_alternative_titles(self, dataset_dict, dataset_ref):
        if not list(self.g.objects(dataset_ref, DCT.alternative)):
            return
        if self._alternative_title_is_per_language():
            titles = self._translated(dataset_ref, DCT.alternative)
        else:
            titles = sorted({text for text in self._object_value_list(dataset_ref, DCT.alternative) if text})
        self._replace_field(dataset_dict, "alternative_title", titles)

    def _add_alternative_titles(self, dataset_ref, dataset_dict):
        titles = dataset_dict.get("alternative_title")
        if isinstance(titles, dict):
            self._add_translated(dataset_ref, DCT.alternative, titles)
            return
        for title in self._strings(titles):
            self.g.add((dataset_ref, DCT.alternative, Literal(title)))

    # --- provenance: a list of statements, each with a text per language -------------------

    def _provenance_is_a_list(self):
        return bool((self._schema_field("provenance") or {}).get("repeating_subfields"))

    def _read_provenance(self, dataset_dict, dataset_ref):
        if not self._provenance_is_a_list():
            return
        statements = []
        for node in self._sorted_nodes(dataset_ref, DCT.provenance):
            if isinstance(node, Literal):
                labels = {getattr(node, "language", None) or self._default_lang: str(node)}
            else:
                labels = self._translated(node, RDFS.label)
            if labels:
                statements.append({"label_translated": labels})
        self._replace_field(dataset_dict, "provenance", sorted(statements, key=lambda s: json.dumps(s, sort_keys=True)))

    def _add_provenance(self, dataset_ref, statements):
        for statement in self._as_list_of_dicts(statements):
            labels = self._language_map(statement.get("label_translated"))
            if not labels:
                continue
            node = BNode()
            self.g.add((dataset_ref, DCT.provenance, node))
            self.g.add((node, RDF.type, DCT.ProvenanceStatement))
            self._add_translated(node, RDFS.label, labels)

    @staticmethod
    def _language_map(value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return {}
        return {lang: text for lang, text in value.items() if text} if isinstance(value, dict) else {}

    # --- what the model types differently from the shared writer ------------------------------

    def _write_what_the_model_types_differently(self, dataset_ref, dataset_dict):
        """
        Identifiers are text, never IRIs; the dates are ``xsd:dateTime`` with a time zone; a sample is an IRI; the
        dataset has ``dcat:hasVersion`` only; one ``dct:issued`` and ``dct:modified`` of a node.
        """
        self.g.remove((dataset_ref, DCT.hasVersion, None))
        self._identifiers_as_text(dataset_ref)
        for resource in dataset_dict.get("resources", []):
            for service in self._as_list_of_dicts(resource.get("access_services")):
                node = self._access_service_node(service)
                if node is not None:
                    self._identifiers_as_text(node)

        for sample in list(self.g.objects(dataset_ref, ADMS.sample)):
            if isinstance(sample, Literal) and IRI_SCHEME.match(str(sample)):
                self.g.remove((dataset_ref, ADMS.sample, sample))
                self.g.add((dataset_ref, ADMS.sample, CleanedURIRef(str(sample))))

        self._write_the_dates_as_date_times()

    def _identifiers_as_text(self, node):
        for identifier in list(self.g.objects(node, DCT.identifier)):
            if isinstance(identifier, URIRef):
                self.g.remove((node, DCT.identifier, identifier))
                self.g.add((node, DCT.identifier, Literal(str(identifier))))

    @staticmethod
    def _date_time(value):
        """``value`` as an ``xsd:dateTime`` with a time zone (a date is midnight, a time without one is UTC)."""
        text = str(value or "").strip()
        if not text:
            return ""
        if DATE_ONLY.match(text):
            return f"{text}T00:00:00Z"
        return text if TIME_ZONE.search(text) else f"{text}Z"

    def _write_the_dates_as_date_times(self):
        for predicate in (DCT.issued, DCT.modified):
            found = defaultdict(list)
            for subject, value in self.g.subject_objects(predicate):
                if isinstance(value, Literal):
                    found[subject].append(value)
            for subject, values in found.items():
                texts = {self._date_time(value) for value in values}
                for value in values:
                    self.g.remove((subject, predicate, value))
                for text in sorted(texts):
                    self.g.add((subject, predicate, Literal(text, datatype=XSD.dateTime)))

    def _add_retention_period(self, subject_ref, retention_list):
        """The retention period of a dataset or a distribution: ``dcat:startDate`` and ``dcat:endDate`` as ``xsd:dateTime``."""
        for retention in retention_list or []:
            start, end = self._date_time(retention.get("start")), self._date_time(retention.get("end"))
            if not (start or end):
                continue
            period = BNode()
            self.g.add((subject_ref, HEALTHDCATAP.retentionPeriod, period))
            self.g.add((period, RDF.type, DCT.PeriodOfTime))
            if start:
                self.g.add((period, DCAT.startDate, Literal(start, datatype=XSD.dateTime)))
            if end:
                self.g.add((period, DCAT.endDate, Literal(end, datatype=XSD.dateTime)))

    def _variables_group_ref(self, dataset_ref, number):
        """``healthdcatap:hasVariables`` points to an IRI in the model; a blank node would not validate."""
        return CleanedURIRef(f"{dataset_ref}#variables-{number}")

    # --- the status of a dataset (adms:status) ---------------------------------------------

    def _read_the_status(self, dataset_dict, dataset_ref):
        status = self._first_sorted(dataset_ref, ADMS.status)
        if status and self._schema_field("dataset_status"):
            self._replace_field(dataset_dict, "dataset_status", status)

    def _add_the_status(self, dataset_ref, dataset_dict):
        status = self._get_dict_value(dataset_dict, "dataset_status")
        if status:
            self.g.add((dataset_ref, ADMS.status, URIRefOrLiteral(status)))

    # --- the activities: prov:wasGeneratedBy is 0..*, and an activity has several dct:type ------

    def _read_the_activities(self, dataset_dict, dataset_ref):
        if not self._schema_field("was_generated_by"):
            return
        activities = []
        for node in self._sorted_nodes(dataset_ref, PROV.wasGeneratedBy):
            types = sorted({str(value) for value in self.g.objects(node, DCT.type)})
            activity = {}
            if isinstance(node, URIRef):
                activity["uri"] = str(node)
            if types:
                activity["dct_type"] = types if self._subfield_is_list("was_generated_by", "dct_type") else types[0]
            if activity:
                activities.append(activity)
        self._replace_field(dataset_dict, "was_generated_by", activities)

    def _add_the_activities(self, dataset_ref, dataset_dict):
        for activity in self._as_list_of_dicts(dataset_dict.get("was_generated_by")):
            types = self._strings(activity.get("dct_type"))
            uri = (activity.get("uri") or "").strip()
            if not (types or uri):
                continue
            node = CleanedURIRef(uri) if uri else BNode()
            self.g.add((dataset_ref, PROV.wasGeneratedBy, node))
            self.g.add((node, RDF.type, PROV.Activity))
            for activity_type in types:
                self.g.add((node, DCT.type, CleanedURIRef(activity_type)))

    # --- the other identifiers: an adms:Identifier with a notation and a schema agency ---------

    def _other_identifier_is_an_entity(self):
        return bool((self._schema_field("alternate_identifier") or {}).get("repeating_subfields"))

    def _read_the_other_identifiers(self, dataset_dict, dataset_ref):
        if not self._other_identifier_is_an_entity():
            return
        identifiers = []
        for node in self._sorted_nodes(dataset_ref, ADMS.identifier):
            if isinstance(node, Literal):
                identifier = {"notation": str(node)}
            else:
                identifier = {}
                self._put(identifier, "notation", self._first_sorted(node, SKOS.notation))
                self._put(identifier, "schema_agency", self._first_sorted(node, ADMS.schemaAgency))
            if identifier:
                identifiers.append(identifier)
        self._replace_field(dataset_dict, "alternate_identifier", identifiers)

    def _add_the_other_identifiers(self, dataset_ref, identifiers):
        for identifier in self._as_list_of_dicts(identifiers):
            if not identifier.get("notation"):
                continue
            node = BNode()
            self.g.add((dataset_ref, ADMS.identifier, node))
            self.g.add((node, RDF.type, ADMS.Identifier))
            self.g.add((node, SKOS.notation, Literal(identifier["notation"])))
            if identifier.get("schema_agency"):
                self.g.add((node, ADMS.schemaAgency, Literal(identifier["schema_agency"])))

    # --- the other identifiers of a data service: the same adms:Identifier as on a dataset ----

    def _service_identifier_is_an_entity(self):
        services = self._schema_resource_field("access_services") or {}
        field = next((f for f in services.get("repeating_subfields", []) if f.get("field_name") == "alternate_identifier"), None)
        return bool((field or {}).get("repeating_subfields"))

    def _identifiers_of(self, node):
        identifiers = []
        for identifier_ref in self._sorted_nodes(node, ADMS.identifier):
            if isinstance(identifier_ref, Literal):
                identifier = {"notation": str(identifier_ref)}
            else:
                identifier = {}
                self._put(identifier, "notation", self._first_sorted(identifier_ref, SKOS.notation))
                self._put(identifier, "schema_agency", self._first_sorted(identifier_ref, ADMS.schemaAgency))
            if identifier:
                identifiers.append(identifier)
        return identifiers

    def _parse_access_service_details(self, dataset_dict):
        super()._parse_access_service_details(dataset_dict)
        if not self._service_identifier_is_an_entity():
            return
        for resource_dict in dataset_dict.get("resources", []):
            services = resource_dict.get("access_services")
            is_json = isinstance(services, str)
            services = self._as_list_of_dicts(services)
            for service in services:
                node = self._access_service_node(service)
                if node is not None:
                    service.pop("alternate_identifier", None)
                    identifiers = self._identifiers_of(node)
                    if identifiers:
                        service["alternate_identifier"] = identifiers
            if is_json:
                resource_dict["access_services"] = json.dumps(services)

    def _add_the_service_identifiers(self, dataset_dict):
        if not self._service_identifier_is_an_entity():
            return
        for resource in dataset_dict.get("resources", []):
            for service in self._as_list_of_dicts(resource.get("access_services")):
                node = self._access_service_node(service)
                if node is None:
                    continue
                for old in list(self.g.objects(node, ADMS.identifier)):
                    if isinstance(old, BNode):
                        self.g.remove((old, None, None))
                self.g.remove((node, ADMS.identifier, None))
                self._add_the_other_identifiers(node, service.get("alternate_identifier"))

    # --- agents: the note and the type of an agent in lower case ---------------------------

    def _agents_details(self, subject, predicate, *args, **kwargs):
        """The extra arguments are those of the parent method, which calls itself (with ``_visited`` and
        ``_depth``) in newer versions of ckanext-dcat and skips the agents it has visited: the agents are
        paired with their nodes without those."""
        agents = super()._agents_details(subject, predicate, *args, **kwargs)
        visited = kwargs.get("_visited") or ()
        agent_refs = [ref for ref in self.g.objects(subject, predicate) if ref not in visited]
        for agent, agent_ref in zip(agents, agent_refs):
            note = self._object_value(agent_ref, PUBLISHER_NOTE, multilingual=True)
            if any(note.values()):
                agent["publisher_note"] = note
            types = sorted({str(value) for value in self.g.objects(agent_ref, PUBLISHER_TYPE)})
            if types:
                agent["publisher_type"] = types
        return agents

    def _add_agents(self, dataset_ref, dataset_dict, agent_key, rdf_predicate, first_only=False):
        agents = [agent for agent in self._as_list_of_dicts(dataset_dict.get(agent_key)) if self._not_empty_dict(agent)]
        for agent in agents[:1] if first_only else agents:
            self._add_agent_to_graph(dataset_ref, rdf_predicate, agent)

    def _add_agent_to_graph(self, subject_ref, predicate, agent_dict):
        """
        A foaf:Agent as the model has it: the names (a text per language), the email (``foaf:mbox``), the
        homepage, the type, the identifiers (text, not IRIs), the countries, and the note and the type of a
        publisher. The same for every agent: a publisher, a creator, the agent of an attribution or of a data service.
        """
        uri = (agent_dict.get("uri") or "").strip()
        agent_ref = CleanedURIRef(uri) if uri else BNode()
        self.g.add((subject_ref, predicate, agent_ref))
        self.g.add((agent_ref, RDF.type, FOAF.Agent))

        names = self._language_map(agent_dict.get("name_translated"))
        for lang, text in names.items():
            self.g.add((agent_ref, FOAF.name, Literal(text, lang=lang)))
        name = agent_dict.get("name")
        if name and name not in names.values():
            self.g.add((agent_ref, FOAF.name, Literal(name)))

        for email in self._strings(agent_dict.get("email")):
            self.g.add((agent_ref, FOAF.mbox, URIRef(email if email.startswith("mailto:") else f"mailto:{email}")))
        for page in self._strings(agent_dict.get("url")):
            self.g.add((agent_ref, FOAF.homepage, CleanedURIRef(page)))
        for agent_type in self._strings(agent_dict.get("type")):
            self.g.add((agent_ref, DCT.type, CleanedURIRef(agent_type)))
        for identifier in self._strings(agent_dict.get("identifier")):
            self.g.add((agent_ref, DCT.identifier, Literal(identifier)))
        for country in self._strings(agent_dict.get("country")):
            self.g.add((agent_ref, DCT.spatial, CleanedURIRef(country)))

        note = agent_dict.get("publisher_note")
        if isinstance(note, str) and note.lstrip()[:1] == "{":
            note = self._language_map(note)
        if isinstance(note, dict):
            self._add_translated(agent_ref, PUBLISHER_NOTE, note)
        else:
            for text in self._strings(note):
                self.g.add((agent_ref, PUBLISHER_NOTE, Literal(text)))
        for publisher_type in self._strings(agent_dict.get("publisher_type")):
            self.g.add((agent_ref, PUBLISHER_TYPE, CleanedURIRef(publisher_type)))
        return agent_ref
