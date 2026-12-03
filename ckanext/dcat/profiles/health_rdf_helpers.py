"""
Helpers that the HealthDCAT-AP Release 8 profile and the Health-RI profile share: the data services of a
distribution, the CSVW table groups behind ``healthdcatap:hasVariables``, the relationships with several relations
and roles, the landing page and type of a dataset as lists, the quality certificate, and the small functions the
two profiles use on the graph. Each follows the loaded schema where it can hold one value or several.
"""

import json
import logging

from rdflib import DCAT, FOAF, RDF, RDFS, BNode, Literal, URIRef
from rdflib.namespace import DCTERMS as DCT
from rdflib.namespace import Namespace

from ckanext.dcat.profiles.base import CleanedURIRef, URIRefOrLiteral
from ckanext.dcat.schema_fields import is_multiple_text, subfield_is_multiple_text
from ckanext.dcat.profiles.euro_health_dcat_ap import DQV, HEALTHDCATAP, OA

log = logging.getLogger(__name__)

CSVW = Namespace("http://www.w3.org/ns/csvw#")

# R8 gives the title (1..*), the description and the endpoint description (0..*) of a data service one
# value per language: language maps when the loaded schema declares them as such, a single text otherwise.
MULTILINGUAL_SERVICE_FIELDS = (
    ("title", DCT.title),
    ("description", DCT.description),
    ("endpoint_description", DCAT.endpointDescription),
)

# R8 gives these 0..*: lists when the loaded schema declares them as multiple values, single-valued otherwise.
LISTABLE = (
    ("url", DCAT.landingPage),
    ("dcat_type", DCT.type),
)


class HealthRDFHelpers:
    """A mixin for a profile that extends the HealthDCAT-AP profile: put it before the profile in the bases."""

    def _write_quality_annotations_as_certificates(self, dataset_ref):
        """R8's range for dqv:hasQualityAnnotation is dqv:QualityCertificate, not oa:Annotation."""
        for annotation_ref in self.g.objects(dataset_ref, DQV.hasQualityAnnotation):
            self.g.remove((annotation_ref, RDF.type, OA.Annotation))
            self.g.add((annotation_ref, RDF.type, DQV.QualityCertificate))

    # --- the data services of a distribution ----------------------------------------------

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

    # --- variables: a CSVW table group, tables and columns -------------------------------

    def _parse_variables(self, dataset_ref):
        groups = []
        for group_ref in self._sorted_nodes(dataset_ref, HEALTHDCATAP.hasVariables):
            group = {}
            self._put(group, "title_translated", self._translated(group_ref, DCT.title))

            tables = []
            for table_ref in self._sorted_nodes(group_ref, CSVW.table):
                table = {}
                self._put(table, "title_translated", self._translated(table_ref, DCT.title))
                self._put(table, "keyword", sorted(str(k) for k in self.g.objects(table_ref, DCAT.keyword)))
                self._put(table, "url", self._first_sorted(table_ref, CSVW.url))

                columns = []
                for column_ref in self._sorted_nodes(table_ref, CSVW.column):
                    column = {}
                    self._put(column, "name", self._first_sorted(column_ref, CSVW.name))
                    self._put(column, "title_translated", self._translated(column_ref, CSVW.title))
                    self._put(column, "description_translated", self._translated(column_ref, DCT.description))
                    self._put(column, "datatype", self._first_sorted(column_ref, CSVW.datatype))
                    self._put(column, "property_url", self._first_sorted(column_ref, CSVW.propertyUrl))
                    columns.append(column)
                # The graph has no order; sorting keeps the result stable
                self._put(table, "columns", sorted(columns, key=lambda c: c.get("name", "")))
                tables.append(table)
            self._put(group, "tables", tables)
            groups.append(group)
        return [group for group in groups if group]

    def _variables_group_ref(self, dataset_ref, number):
        """The node of the ``number``th table group of a dataset: a blank node, unless a profile needs an IRI."""
        return BNode()

    def _add_variables(self, dataset_ref, variables):
        for number, group in enumerate(self._as_list_of_dicts(variables), start=1):
            group_ref = self._variables_group_ref(dataset_ref, number)
            self.g.add((dataset_ref, HEALTHDCATAP.hasVariables, group_ref))
            self.g.add((group_ref, RDF.type, CSVW.TableGroup))
            self._add_translated(group_ref, DCT.title, group.get("title_translated"))

            for table in self._as_list_of_dicts(group.get("tables")):
                table_ref = BNode()
                self.g.add((group_ref, CSVW.table, table_ref))
                self.g.add((table_ref, RDF.type, CSVW.Table))
                self._add_translated(table_ref, DCT.title, table.get("title_translated"))
                for keyword in self._as_list(table.get("keyword")):
                    self.g.add((table_ref, DCAT.keyword, Literal(keyword)))
                if table.get("url"):
                    target = self._iri_or_warn(table["url"], "the url of a variable table")
                    if target is not None:
                        self.g.add((table_ref, CSVW.url, target))

                for column in self._as_list_of_dicts(table.get("columns")):
                    column_ref = BNode()
                    self.g.add((table_ref, CSVW.column, column_ref))
                    self.g.add((column_ref, RDF.type, CSVW.Column))
                    if column.get("name"):
                        self.g.add((column_ref, CSVW.name, Literal(column["name"])))
                    self._add_translated(column_ref, CSVW.title, column.get("title_translated"))
                    self._add_translated(column_ref, DCT.description, column.get("description_translated"))
                    if column.get("datatype"):
                        self.g.add((column_ref, CSVW.datatype, Literal(column["datatype"])))
                    if column.get("property_url"):
                        target = self._iri_or_warn(column["property_url"], "the property url of a variable column")
                        if target is not None:
                            self.g.add((column_ref, CSVW.propertyUrl, target))


    def _strings(self, value):
        return [str(item).strip() for item in self._as_list(value) if str(item).strip()]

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

    # --- small helpers -------------------------------------------------------------------

    def _value_of(self, node):
        """What the shared parse makes of one object: a literal as text, a node as its label or text, an IRI as it is."""
        if isinstance(node, Literal):
            return str(node)
        label = next(iter(sorted(self.g.objects(node, RDFS.label), key=str)), None)
        if label is not None:
            return str(label)
        if isinstance(node, BNode):
            return self._blank_node_text(node)
        return str(node)

    def _sorted_nodes(self, subject, predicate):
        """The objects of a property in an order that does not depend on how the graph was built."""

        def key(node):
            if isinstance(node, BNode):
                return (1, "", sorted((str(p), str(o)) for p, o in self.g.predicate_objects(node)))
            return (0, str(node), [])

        return sorted(self.g.objects(subject, predicate), key=key)

    @staticmethod
    def _subfields(field):
        return {f["field_name"] for f in (field or {}).get("repeating_subfields", [])}

    def _first(self, subject, predicate):
        """The first object as a string. Unlike _object_value this never swaps an IRI for its label."""
        value = next(iter(self.g.objects(subject, predicate)), None)
        return str(value) if value is not None else ""

    def _first_sorted(self, subject, predicate):
        """The first of the objects by their text: the same on every run. Never swaps an IRI for its label."""
        return next(iter(sorted(str(value) for value in self.g.objects(subject, predicate))), "")

    def _translated(self, subject, predicate):
        values = self._object_value(subject, predicate, multilingual=True)
        return {lang: text for lang, text in values.items() if text}

    def _add_translated(self, subject, predicate, translations):
        if isinstance(translations, dict):
            for lang, text in translations.items():
                if text:
                    self.g.add((subject, predicate, Literal(text, lang=lang or None)))

    @staticmethod
    def _put(target, key, value):
        if value:
            target[key] = value

    @staticmethod
    def _first_value(value):
        if isinstance(value, (list, tuple)):
            value = next((v for v in value if v), "")
        return value or ""

    @staticmethod
    def _as_list(value):
        if isinstance(value, str):
            if value.lstrip()[:1] not in ("[", "{"):
                # Only a JSON list or object is decoded: "1e5", "true" and "null" are text
                return [value] if value.strip() else []
            try:
                value = json.loads(value)
            except ValueError:
                return [value] if value else []
        if isinstance(value, (list, tuple)):
            return [v for v in value if v]
        return [value] if value else []

    @classmethod
    def _as_list_of_dicts(cls, value):
        return [item for item in cls._as_list(value) if isinstance(item, dict)]
