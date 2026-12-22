"""
What happens in a real harvest (CKAN database, Solr and the harvest queues) with the identity of a
dataset and with a value CKAN rejects:

* two sources that publish the same dataset URI each keep their own dataset;
* a second harvest of a source updates its dataset;
* a source that is deleted (and not cleared) and created again, or whose history was cleared, adopts the datasets
  of the same organization that no active source imported instead of duplicating them; a dataset that an active
  source imported, or one of another organization, is not taken;
* a dataset with a value CKAN rejects is rejected, and its last good version stays, unless the source sets
  `drop_invalid_values`: then the value is left out and reported, and the report is kept when a later step of the
  import fails.
"""
import json

import pytest
import responses
from unittest.mock import patch

import ckan.model as model
import ckan.plugins as p
import ckanext.harvest.model as harvest_model
from ckantoolkit.tests import helpers

from ckanext.dcat.tests.harvester import test_harvester
from ckanext.dcat.tests.harvester.test_harvester import FunctionalHarvestTest, clean_queues  # noqa: F401

DATASET_URI = "https://data.some.org/catalog/datasets/1"
FIRST_URL = "http://first.example.org/catalog.rdf"
SECOND_URL = "http://second.example.org/catalog.rdf"

CATALOG = """<?xml version="1.0" encoding="utf-8" ?>
<rdf:RDF xmlns:dct="http://purl.org/dc/terms/" xmlns:dcat="http://www.w3.org/ns/dcat#"
         xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <dcat:Catalog rdf:about="https://data.some.org/catalog">
    <dcat:dataset>
      <dcat:Dataset rdf:about="%(uri)s">
        <dct:title>Example dataset 1</dct:title>
        %(distribution)s
      </dcat:Dataset>
    </dcat:dataset>
  </dcat:Catalog>
</rdf:RDF>
"""
PLAIN = CATALOG % {"uri": DATASET_URI, "distribution": ""}
BAD_SIZE = CATALOG % {
    "uri": DATASET_URI,
    "distribution": """<dcat:distribution><dcat:Distribution rdf:about="https://data.some.org/dist/1">
        <dcat:accessURL rdf:resource="https://data.some.org/files/1"/>
        <dcat:byteSize>large</dcat:byteSize>
      </dcat:Distribution></dcat:distribution>""",
}


def _with_version(version):
    catalog = CATALOG.replace("<rdf:RDF ", '<rdf:RDF xmlns:owl="http://www.w3.org/2002/07/owl#" ', 1)
    return catalog % {"uri": DATASET_URI, "distribution": "<owl:versionInfo>%s</owl:versionInfo>" % version}


def _datasets():
    return model.Session.query(model.Package).filter(model.Package.type == "dataset", model.Package.state == "active")


def _guid_objects(source_id):
    return (
        model.Session.query(harvest_model.HarvestObject)
        .filter(harvest_model.HarvestObject.harvest_source_id == source_id)
        .all()
    )


@pytest.mark.usefixtures("with_plugins", "clean_db", "clean_index", "clean_queues")
@pytest.mark.ckan_config("ckan.plugins", "dcat harvest dcat_rdf_harvester test_rdf_harvester")
class TestIdentityAndImport(FunctionalHarvestTest):
    def _serve(self, url, content):
        self._add_responses_solr_passthru()
        responses.add(responses.GET, url, body=content, content_type="application/rdf+xml")
        responses.add(responses.HEAD, url, status=405, content_type="application/rdf+xml")

    def _source(self, url, name):
        return self._create_harvest_source(url, name=name, title=name)

    def _source_dropping_invalid_values(self, url, name):
        return self._create_harvest_source(
            url, name=name, title=name, config=json.dumps({"drop_invalid_values": True})
        )

    @responses.activate
    def test_two_sources_with_the_same_dataset_uri_each_keep_their_own_dataset(self):
        self._serve(FIRST_URL, PLAIN)
        self._serve(SECOND_URL, PLAIN)
        first = self._source(FIRST_URL, "first-source")
        second = self._source(SECOND_URL, "second-source")

        self._run_full_job(first["id"])
        self._run_full_job(second["id"])

        assert _datasets().count() == 2
        first_package = _guid_objects(first["id"])[0].package_id
        second_package = _guid_objects(second["id"])[0].package_id
        assert first_package and second_package and first_package != second_package

    @responses.activate
    def test_the_second_source_does_not_overwrite_the_dataset_of_the_first(self):
        self._serve(FIRST_URL, PLAIN)
        self._serve(SECOND_URL, PLAIN.replace("Example dataset 1", "Changed by the second source"))
        first = self._source(FIRST_URL, "first-source")
        second = self._source(SECOND_URL, "second-source")

        self._run_full_job(first["id"])
        self._run_full_job(second["id"])

        package = helpers.call_action("package_show", id=_guid_objects(first["id"])[0].package_id)
        assert package["title"] == "Example dataset 1"

    @responses.activate
    def test_a_second_harvest_of_a_source_updates_its_dataset(self):
        self._serve(FIRST_URL, PLAIN)
        first = self._source(FIRST_URL, "first-source")
        self._run_full_job(first["id"])
        self._run_jobs(first["id"])  # finishes the first job, so the next one can be created
        package_id = _guid_objects(first["id"])[0].package_id

        responses.replace(responses.GET, FIRST_URL, body=PLAIN.replace("Example dataset 1", "Renamed"), content_type="application/rdf+xml")
        self._run_full_job(first["id"])

        assert _datasets().count() == 1
        assert helpers.call_action("package_show", id=package_id)["title"] == "Renamed"
        current = [o for o in _guid_objects(first["id"]) if o.current]
        assert len(current) == 1 and current[0].package_id == package_id

    @responses.activate
    def test_a_source_deleted_without_clearing_and_created_again_adopts_its_datasets(self):
        # ckanext-harvest only flags a deleted source as inactive and keeps its harvest objects
        self._serve(FIRST_URL, PLAIN)
        first = self._source(FIRST_URL, "first-source")
        self._run_full_job(first["id"])
        self._run_jobs(first["id"])  # finishes the first job
        original = _guid_objects(first["id"])[0].package_id

        helpers.call_action("harvest_source_delete", {}, id=first["id"])
        again = self._source(FIRST_URL, "first-source-again")
        self._run_full_job(again["id"])

        assert [dataset.id for dataset in _datasets()] == [original]
        assert _guid_objects(again["id"])[0].package_id == original

    @responses.activate
    def test_a_dataset_that_no_source_imported_is_not_taken_over(self):
        # made by hand, or through the API or the CLI: the harvest must not overwrite or move it
        self._add_responses_solr_passthru()
        user = helpers.call_action("get_site_user")
        organization = helpers.call_action("organization_create", {"user": user["name"]}, name="org-of-the-hand")
        other = helpers.call_action("organization_create", {"user": user["name"]}, name="org-of-the-source")
        manual = helpers.call_action(
            "package_create",
            name="made-by-hand",
            title="Made by hand",
            owner_org=organization["id"],
            extras=[{"key": "guid", "value": DATASET_URI}],
        )
        self._serve(FIRST_URL, PLAIN)
        first = self._create_harvest_source(
            FIRST_URL, name="first-source", title="first-source", owner_org=other["id"]
        )

        self._run_full_job(first["id"])

        untouched = helpers.call_action("package_show", id=manual["id"])
        assert untouched["title"] == "Made by hand" and untouched["owner_org"] == organization["id"]
        # the harvest made a dataset of its own next to it
        assert _datasets().count() == 2
        assert _guid_objects(first["id"])[0].package_id != manual["id"]

    @responses.activate
    def test_a_dataset_that_another_source_imported_is_not_adopted(self):
        self._serve(FIRST_URL, PLAIN)
        self._serve(SECOND_URL, PLAIN)
        first = self._source(FIRST_URL, "first-source")
        self._run_full_job(first["id"])
        second = self._source(SECOND_URL, "second-source")

        self._run_full_job(second["id"])

        owned_by_first = _guid_objects(first["id"])[0].package_id
        assert _guid_objects(second["id"])[0].package_id != owned_by_first

    def _organisations(self, *names):
        user = helpers.call_action("get_site_user")
        return [helpers.call_action("organization_create", {"user": user["name"]}, name=name) for name in names]

    @pytest.mark.parametrize("keep_current", [False, True])
    @responses.activate
    def test_a_source_whose_history_was_cleared_updates_its_datasets(self, keep_current):
        # ckan harvester source clear-history (without -k) deletes every harvest object of the source and keeps
        # its datasets: nothing but the guid extra says which dataset belongs to which guid any more
        self._add_responses_solr_passthru()
        (organization,) = self._organisations("org-of-the-source")
        self._serve(FIRST_URL, PLAIN)
        first = self._create_harvest_source(FIRST_URL, name="first-source", title="first-source", owner_org=organization["id"])
        self._run_full_job(first["id"])
        self._run_jobs(first["id"])
        original = _guid_objects(first["id"])[0].package_id

        helpers.call_action("harvest_source_job_history_clear", {}, id=first["id"], keep_current=keep_current)
        self._run_full_job(first["id"])

        assert [dataset.id for dataset in _datasets()] == [original]
        assert [o.package_id for o in _guid_objects(first["id"]) if o.current] == [original]

    @responses.activate
    def test_an_unrelated_source_of_another_organisation_does_not_adopt_the_datasets_of_a_deleted_source(self):
        self._add_responses_solr_passthru()
        org_a, org_b = self._organisations("org-a", "org-b")
        self._serve(FIRST_URL, PLAIN.replace("Example dataset 1", "Published by A"))
        self._serve(SECOND_URL, PLAIN.replace("Example dataset 1", "Published by B"))
        first = self._create_harvest_source(FIRST_URL, name="first-source", title="first-source", owner_org=org_a["id"])
        self._run_full_job(first["id"])
        self._run_jobs(first["id"])
        original = _guid_objects(first["id"])[0].package_id
        helpers.call_action("harvest_source_delete", {}, id=first["id"])
        second = self._create_harvest_source(SECOND_URL, name="second-source", title="second-source", owner_org=org_b["id"])

        self._run_full_job(second["id"])

        untouched = helpers.call_action("package_show", id=original)
        assert untouched["title"] == "Published by A" and untouched["owner_org"] == org_a["id"]
        assert _datasets().count() == 2
        assert _guid_objects(second["id"])[0].package_id != original

    @responses.activate
    def test_a_dataset_of_the_same_organisation_that_no_active_source_imported_is_adopted(self):
        # the price of the clear-history case above: a dataset with the guid that has no harvest object
        # looks the same whether its history was cleared or someone made it by hand in the same organisation
        self._add_responses_solr_passthru()
        (organization,) = self._organisations("org-of-both")
        user = helpers.call_action("get_site_user")
        manual = helpers.call_action(
            "package_create",
            {"user": user["name"]},
            name="made-by-hand",
            title="Made by hand",
            owner_org=organization["id"],
            extras=[{"key": "guid", "value": DATASET_URI}],
        )
        self._serve(FIRST_URL, PLAIN)
        first = self._create_harvest_source(FIRST_URL, name="first-source", title="first-source", owner_org=organization["id"])

        self._run_full_job(first["id"])

        assert [dataset.id for dataset in _datasets()] == [manual["id"]]
        assert helpers.call_action("package_show", id=manual["id"])["title"] == "Example dataset 1"

    @responses.activate
    def test_a_dataset_that_an_active_source_of_the_same_organisation_imported_is_not_adopted(self):
        self._add_responses_solr_passthru()
        (organization,) = self._organisations("org-of-both")
        self._serve(FIRST_URL, PLAIN)
        self._serve(SECOND_URL, PLAIN)
        first = self._create_harvest_source(FIRST_URL, name="first-source", title="first-source", owner_org=organization["id"])
        self._run_full_job(first["id"])
        second = self._create_harvest_source(SECOND_URL, name="second-source", title="second-source", owner_org=organization["id"])

        self._run_full_job(second["id"])

        assert _datasets().count() == 2

    @responses.activate
    def test_a_resource_size_that_is_not_an_integer_is_left_out_and_reported_on_its_property(self):
        self._serve(FIRST_URL, BAD_SIZE)
        first = self._source(FIRST_URL, "first-source")

        self._run_full_job(first["id"])

        (harvest_object,) = _guid_objects(first["id"])
        package = helpers.call_action("package_show", id=harvest_object.package_id)
        (resource,) = package["resources"]
        assert not resource.get("size")
        (error,) = harvest_object.errors
        assert "property dcat:byteSize" in error.message and "not an integer" in error.message
        assert harvest_object.report_status == "added", "the dataset is still imported"

    @responses.activate
    def test_a_dataset_that_does_not_validate_is_rejected_by_default_and_its_last_good_version_stays(self):
        self._serve(FIRST_URL, _with_version("1.0"))
        first = self._source(FIRST_URL, "first-source")
        self._run_full_job(first["id"])
        self._run_jobs(first["id"])
        (harvest_object,) = _guid_objects(first["id"])
        assert helpers.call_action("package_show", id=harvest_object.package_id)["version"] == "1.0"

        responses.reset()
        self._serve(FIRST_URL, _with_version("2." + "0" * 120))
        self._run_full_job(first["id"], num_objects=1)

        package = helpers.call_action("package_show", id=harvest_object.package_id)
        assert package["version"] == "1.0"
        errors = [error.message for obj in _guid_objects(first["id"]) for error in obj.errors]
        assert errors and not any(" | property " in m for m in errors)

    @responses.activate
    def test_a_source_that_drops_invalid_values_imports_the_dataset_without_them_and_reports_them(self):
        self._serve(FIRST_URL, _with_version("2." + "0" * 120))
        first = self._source_dropping_invalid_values(FIRST_URL, "first-source")

        self._run_full_job(first["id"])

        (harvest_object,) = _guid_objects(first["id"])
        package = helpers.call_action("package_show", id=harvest_object.package_id)
        assert not package.get("version")
        messages = [error.message for error in harvest_object.errors]
        assert len(messages) == 1 and " | property version | " in messages[0] and "(value 2." in messages[0]

    @responses.activate
    def test_a_resource_size_that_is_not_an_integer_is_left_out_and_reported_when_the_source_drops_invalid_values(self):
        self._serve(FIRST_URL, BAD_SIZE)
        first = self._source_dropping_invalid_values(FIRST_URL, "first-source")

        self._run_full_job(first["id"])

        (harvest_object,) = _guid_objects(first["id"])
        package = helpers.call_action("package_show", id=harvest_object.package_id)
        (resource,) = package["resources"]
        assert resource["url"] == "https://data.some.org/files/1"
        assert not resource.get("size")
        messages = [error.message for error in harvest_object.errors]
        assert len(messages) == 1 and messages[0].startswith("%s | distribution " % messages[0].split(" | ")[0])
        assert " | property size | " in messages[0] and "(value large)" in messages[0]

    @responses.activate
    def test_the_report_is_kept_when_a_plugin_fails_after_the_import(self):
        self._serve(FIRST_URL, BAD_SIZE)
        first = self._source_dropping_invalid_values(FIRST_URL, "first-source")

        with patch.object(test_harvester.TestRDFHarvester, "after_create", lambda self, *args: "plugin failed"):
            self._run_full_job(first["id"])

        (harvest_object,) = _guid_objects(first["id"])
        messages = [error.message for error in harvest_object.errors]
        assert any(" | property " in m for m in messages)
        assert any("plugin failed" in m for m in messages)

    @responses.activate
    def test_an_unexpected_error_of_the_import_is_reported_and_leaves_no_reference_to_a_missing_dataset(self):
        self._serve(FIRST_URL, PLAIN)
        first = self._source(FIRST_URL, "first-source")
        get_action = p.toolkit.get_action

        def failing_create(context, data_dict):
            raise RuntimeError("the dataset could not be created")

        def get_action_failing_on_create(name):
            return failing_create if name == "package_create" else get_action(name)

        with patch.object(p.toolkit, "get_action", get_action_failing_on_create):
            self._run_full_job(first["id"])

        assert _datasets().count() == 0
        (harvest_object,) = _guid_objects(first["id"])
        assert harvest_object.package_id is None
        messages = [error.message for error in harvest_object.errors]
        assert len(messages) == 1 and "the dataset could not be created" in messages[0]
