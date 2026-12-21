## Mapping between CKAN fields and HealthDCAT-AP

This page lists how the health-specific CKAN dataset fields map to the
[HealthDCAT-AP](https://data.health.europa.eu/healthdcat-ap/) properties (namespace
`healthdcatap:` = `http://healthdataportal.eu/ns/health#`, plus `dpv:`, `dqv:`, `oa:` and, for R8,
`cv:`, `csvw:`, `time:` and `geodcatap:`). The plain DCAT-AP fields are in [mapping.md](mapping.md).

**The CKAN field names are the same in every profile.** A profile decides only how a field is read
from and written to RDF. Two health profiles exist:

| RDF profile (entry point) | Class | HealthDCAT-AP version |
|---|---|---|
| `euro_health_dcat_ap` | `EuropeanHealthDCATAPProfile` | HealthDCAT-AP, the model before Release 8. |
| `euro_health_dcat_ap_r8` | `EuropeanHealthDCATAPR8Profile` | HealthDCAT-AP Release 8. |

The R8 profile builds on the first and overrides only where R8 differs, so a row is the same for
both unless its "R8" column says otherwise. Both profiles read and write the same CKAN fields. A harvest
source can select a metadata profile, see [Profile of a harvest source](harvester.md#profile-of-a-harvest-source).

Repeated values are written as repeated triples, not as an `rdf:List`.

### Dataset fields

| CKAN field | RDF property | Stored as | Both profiles | R8 |
|---|---|---|---|---|
| `analytics` | `healthdcatap:analytics` | list of IRIs | Also read as distributions. | Same. |
| `code_values` | `healthdcatap:hasCodeValues` | list | An IRI when the value starts with `http(s)`, otherwise a literal. | Always a literal: R8's range is literal. |
| `coding_system` | `healthdcatap:hasCodingSystem` | list | An IRI or a literal. | The node is typed `dct:Standard`; free text goes in a typed node as `dct:title`. |
| `health_category` | `healthdcatap:healthCategory` | list | An IRI or a literal. | A bare code of the health categories vocabulary is written as its IRI (see below); free text becomes a `skos:Concept` with a `skos:prefLabel`. |
| `health_theme` | `healthdcatap:healthTheme` | list | An IRI or a literal. | Same treatment as `health_category`. |
| `legal_basis` | `dpv:hasLegalBasis` | list | An IRI or a literal. | The node is typed `dpv:LegalBasis`. |
| `personal_data` | `dpv:hasPersonalData` | list | An IRI. | The node is typed `dpv:PersonalData`. |
| `purpose` | `dpv:hasPurpose` | list | An IRI or a literal. | The node is typed `dpv:Purpose`. |
| `population_coverage` | `healthdcatap:populationCoverage` | text | Free text; one value per language with the multilingual schema. | Same. |
| `min_typical_age`, `max_typical_age`, `number_of_records`, `number_of_unique_individuals` | `healthdcatap:minTypicalAge`, `maxTypicalAge`, `numberOfRecords`, `numberOfUniqueIndividuals` | integer | Written as `xsd:nonNegativeInteger`; a value that is not one is written as a plain literal. | Same. |
| `quality_annotation` | `dqv:hasQualityAnnotation` | list of `body`, `target`, `motivated_by` | An `oa:Annotation` with `oa:hasBody`, `oa:hasTarget`, `oa:motivatedBy`. Parsing keeps an annotation only when its body and target are `http(s)` IRIs, and says in the log when it does not. The field holds one body, one target and one motivation: of several the first IRI by text is kept, and the others, and any value that is not an `http(s)` IRI, are named in a warning. | The node is typed `dqv:QualityCertificate`, the range R8 requires. |
| `retention_period` | `healthdcatap:retentionPeriod` | list of `start`, `end` | A `dct:PeriodOfTime` with `dcat:startDate` and `dcat:endDate`. A distribution carries its own, as `resources[].retention_period`. | Same. |
| `hdab` | `healthdcatap:hdab` | list of agents | See agents below. | See agents below. |
| `qualified_attribution` | `prov:qualifiedAttribution` | list of `agent`, `role` | A `prov:Attribution` with one `prov:agent` and one `dcat:hadRole`. | `role` is a list (R8 allows one or more), written by the R8 profile itself; a schema that holds one role keeps the first, with a warning. |
| `qualified_relation` | `dcat:qualifiedRelation` | list of `uri`, `relation`, `role` | A `dcat:Relationship` with one `dct:relation` and one `dcat:hadRole`. | `relation` and `role` are lists (R8 allows one or more of each), sorted when read. A schema that holds one value keeps the first, with a warning. |
| `trusted_data_holder` | `healthdcatap:trustedDataHolder` | boolean | Read and written. | Not an R8 property: neither read nor written, and the R8 schema has no field for it. |
| `dataset_status` | `adms:status` | choice | Read and written by the `euro_dcat_ap_nl` profile when it is in the profile chain. | Not part of the R8 chain, and the R8 schema has no field for it. |

Fields only R8 has:

| CKAN field | RDF property | Stored as | Notes |
|---|---|---|---|
| `alternative_title` | `dct:alternative` | list of text | |
| `has_structured_data` | `healthdcatap:hasStructuredData` | boolean | Written as `xsd:boolean`. A value that is not a boolean (`true`, `false`, `1`, `0`) is neither read nor written, with a warning. R8 asks for variables when it is true; that is not checked. |
| `variables` | `healthdcatap:hasVariables` | nested list | A `csvw:TableGroup` (`dct:title`) holding `csvw:Table`s (`dct:title`, `dcat:keyword`, `csvw:url`) holding `csvw:Column`s (`csvw:name`, `csvw:title`, `dct:description`, `csvw:datatype`, `csvw:propertyUrl`). |
| `custodian` | `geodcatap:custodian` | agent | Same agent shape as `hdab`; R8 allows one, so all values are read and only the first is written, with a warning. |
| `hdab_coordinator` | `healthdcatap:hdabCoordinator` | agent | Same agent shape as `hdab`; R8 allows one, so all values are read and only the first is written, with a warning. |
| `related_resource` | `dct:relation` | list | In every profile this is also kept as a free extra by the shared DCAT-AP code; R8 makes it a schema field. |
| `source` | `dct:source` | list | As `related_resource`, for `dct:source`. |
| `resources[].access_services[].documentation` | `foaf:page` on the `dcat:DataService` | list of IRIs | |
| `resources[].checksum` | `spdx:checksum` on the `dcat:Distribution` | list of one: `algorithm`, `checksum_value` | A `spdx:Checksum` with one `spdx:algorithm` (an SPDX `checksumAlgorithm_*` IRI) and one `spdx:checksumValue`, written as lower case `xsd:hexBinary`. A value that only has another notation (`sha256:AB12`, `AB:12`) is read as lower case hex. A value that is not hexadecimal is kept as it is when read, with a warning, and the checksum is not written. R8 allows one checksum: when there are more, the first is written and a warning says so. A schema with the plain fields `hash` and `hash_algorithm` instead of a `checksum` entity keeps them, and the profile writes no `checksum`. |
| `resources[].has_policy` | `odrl:hasPolicy` on the `dcat:Distribution` | IRI | At most one. The policy itself (its permissions and prohibitions) is not modelled: a policy that is a blank node is dropped with a warning, and a value that is not an IRI is not written. |

### Agents

`publisher`, `hdab`, `custodian` and `hdab_coordinator` are agents.

- **`euro_health_dcat_ap`**: a flat `foaf:Agent` with `vcard:hasEmail` and `foaf:homepage`, and the
  publisher note and type as `healthdcatap:publisherNote` and `healthdcatap:publisherType`.
- **`euro_health_dcat_ap_r8`**: an agent with contact data has one `cv:ContactPoint` holding the email
  (`cv:email`), the contact page (`cv:contactPage`), the telephone (`cv:telephone`) and the opening
  hours (`cv:openingHours`, `cv:specialOpeningHoursSpecification`, as `time:TemporalEntity`, each
  with a `dct:description` in every language and one or more `cv:frequency`, a list). The
  publisher note is written as `dct:description`: R8 allows one, so the one in the default language is written (else the first by language), with a warning when there are more. The email, the contact page and the telephone are
  `0..n` on a contact point, so, where the schema declares them as multiple values, `email`, `url` and `telephone` are lists and every value is read and
  written (sorted, so a re-parse is stable). The flat terms of the other profile are still read, for
  agents that carry them, and are not written. When R8 gives an agent several contact points only the
  first is read, with a warning. A schema that holds one value in these subfields gets the first value,
  with a warning. A contact point that has neither an email nor a contact page, and opening hours without a
  description, are written with a warning: R8 requires them.

The subfields R8 adds to the contact point (`telephone`, `opening_hours`, `special_opening_hours`) are kept
only where the loaded scheming schema defines them as subfields of the agent. A parsed value for a subfield the
loaded schema lacks is dropped, with a warning.

### Vocabulary IRIs (R8)

R8 requires concepts from the HealthDCAT-AP vocabularies under
`https://hdeu-dcat.data.health.europa.eu/resource/authority/`. The R8 profile writes a bare code as
the IRI in its vocabulary only when it is one of the codes of that vocabulary: the lists are closed and kept in
`ckanext/dcat/profiles/r8_authority_codes.py`. A value that merely looks like a code (an acronym, a version number, a
word that is not in the list) stays text. A value that is already an IRI (a Wikidata or ADMS one, for
example) is left as it is. There is no crosswalk from those to the new vocabularies.

| CKAN field | Vocabulary |
|---|---|
| `health_category` | `healthcategories` |
| `health_theme` | `health-theme` |
| `coding_system` | `coding-system` |
| `conforms_to` | `standard` |
| publisher type | `publisher-type` |
| `was_generated_by` activity type | `health-activity` |

### Values R8 allows several of

R8 allows several values for `dcat_type` (`dct:type`) and the landing page (`url`,
`dcat:landingPage`), when the loaded schema declares both as multiple values: the profile reads every value, sorted, and
writes all of them. A schema that holds one value in them keeps the
first, with a warning that names the kept and the dropped values. "First" is the first by text, so it is the same on every harvest, whatever the order of the source. `identifier` stays single-valued: the first value is kept and a warning is logged,
because consumers of the catalogue read it as one string.

The same goes for the properties of a distribution that R8 gives `0..*`: the access URL
(`resources[].access_url`, `dcat:accessURL`) and the download URL (`resources[].download_url`,
`dcat:downloadURL`) are lists of IRIs, sorted when read, and `resources[].rights` (`dct:rights`) is a list of
statements, each a `dct:RightsStatement` with an optional `uri` and a `label_translated` per language
(`rdfs:label`). A statement that is a blank node has no `uri`. A schema that holds one value in the access URL or
the download URL keeps the first, with a warning, and one that holds the rights as
text (a language map) is read and written as one text.

### Data service texts

R8 gives the title (`1..*`), the description and the endpoint description (`0..*`) of a `dcat:DataService`, which
is one text per language. With a schema whose subfields are language maps (`access_services[].title`,
`description`, `endpoint_description`) the profile reads every language and writes each as a
language-tagged literal; a language left empty is not written, and an endpoint description that is an IRI (a link to
an OpenAPI document, say) is written as an IRI. Texts in the same language are joined, as for the other language
maps; an IRI and a text in the same language are joined into one text, which is then no longer an IRI. A schema
that holds one text keeps the first, with a warning.

### Language-specific values

Several values in the same language (two `dct:provenance` statements in English, say) are all kept by
the R8 profile: they are joined, sorted, with a blank line, with a warning.

For language-specific literals (for example `population_coverage`, `publisher_note`, `title`,
resource `rights`), use a Fluent-aware schema, for example
`ckanext.dcat.schemas:health_dcat_ap_multilingual.yaml`
together with `ckanext.dcat.schemas:presets.yaml` and the Fluent presets.

!!! Note
    See [EuropeanHealthDCATAPProfile](https://github.com/Health-RI/healthri-ckanext-dcat/blob/main/ckanext/dcat/profiles/euro_health_dcat_ap.py)
    and `euro_health_dcat_ap_r8.py` in the same folder for implementation details.
