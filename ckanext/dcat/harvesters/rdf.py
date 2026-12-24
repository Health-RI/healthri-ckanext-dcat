from sqlalchemy import true
import json
import uuid
import logging
import hashlib
import traceback

import sqlalchemy as sa

import ckan.plugins as p
import ckan.model as model

import ckan.lib.plugins as lib_plugins

from ckanext.harvest.model import HarvestObject, HarvestObjectExtra, HarvestSource
from ckanext.harvest.logic.schema import unicode_safe
from ckanext.dcat.harvesters.base import DCATHarvester
from ckanext.dcat.harvesters.guard import guard_fetch, guard_gather, guard_import
from ckanext.dcat.harvesters.invalid_values import call_dropping_invalid_values
from ckanext.dcat.problems import messages_for_drops, messages_for_parse_problems, object_error_messages
from ckanext.dcat.metadata_profiles import (
    METADATA_PROFILE_EXTRA,
    MetadataProfileError,
    installed_rdf_profiles,
    resolve_source_profile,
)
from ckanext.dcat.exceptions import RDFProfileException
from ckanext.dcat.processors import RDFParserException, RDFParser
from ckanext.dcat.interfaces import IDCATRDFHarvester

log = logging.getLogger(__name__)


# Source config key: import a dataset without the values CKAN rejects (see ckanext.dcat.harvesters.invalid_values).
# Off by default: a dataset with a value that does not validate is rejected and its last good version stays.
DROP_INVALID_VALUES_KEY = 'drop_invalid_values'


# Key of a HarvestObjectExtra on a dataset that points at a series that did not exist when it was imported: the
# link is set when the series is imported (or at once, when it turns out to exist by then).
PENDING_SERIES_KEY = 'pending_series'


def drops_invalid_values(source_config):
    '''Whether the source asked for its datasets to be imported without the values CKAN rejects.'''
    return isinstance(source_config, dict) and source_config.get(DROP_INVALID_VALUES_KEY) is True


class DCATRDFHarvester(DCATHarvester):

    def info(self):
        return {
            'name': 'dcat_rdf',
            'title': 'Generic DCAT RDF Harvester',
            'description': 'Harvester for DCAT datasets from an RDF graph'
        }

    _names_taken = []

    def _get_dict_value(self, _dict, key, default=None):
        '''
        Returns the value for the given key on a CKAN dict

        By default a key on the root level is checked. If not found, extras
        are checked, both with the key provided and with `dcat_` prepended to
        support legacy fields.

        If not found, returns the default value, which defaults to None
        '''

        if key in _dict:
            return _dict[key]

        for extra in _dict.get('extras', []):
            if extra['key'] == key or extra['key'] == 'dcat_' + key:
                return extra['value']

        return default

    def _get_guid(self, dataset_dict, source_url=None):
        '''
        Try to get a unique identifier for a harvested dataset

        It will be the first found of:
         * URI (rdf:about)
         * dcat:identifier
         * Source URL + Dataset name
         * Dataset name

         The last two are obviously not optimal, as depend on title, which
         might change.

         Returns None if no guid could be decided.
        '''
        guid = None

        guid = (
            self._get_dict_value(dataset_dict, 'uri') or
            self._get_dict_value(dataset_dict, 'identifier')
        )
        if guid:
            return guid

        if dataset_dict.get('name'):
            guid = dataset_dict['name']
            if source_url:
                guid = source_url.rstrip('/') + '/' + guid
        return guid

    def _mark_datasets_for_deletion(self, guids_in_source, harvest_job):
        '''
        Given a list of guids in the remote source, checks which in the DB
        need to be deleted

        To do so it queries all guids in the DB for this source and calculates
        the difference.

        For each of these creates a HarvestObject with the dataset id, marked
        for deletion.

        Returns a list with the ids of the Harvest Objects to delete.
        '''

        object_ids = []

        # Get all previous current guids and dataset ids for this source
        query = model.Session.query(HarvestObject.guid, HarvestObject.package_id) \
                             .filter(HarvestObject.current == true()) \
                             .filter(HarvestObject.harvest_source_id==harvest_job.source.id)

        guid_to_package_id = {}
        for guid, package_id in query:
            guid_to_package_id[guid] = package_id

        guids_in_db = list(guid_to_package_id.keys())

        # Get objects/datasets to delete (ie in the DB but not in the source)
        guids_to_delete = set(guids_in_db) - set(guids_in_source)

        # Create a harvest object for each of them, flagged for deletion
        for guid in guids_to_delete:
            obj = HarvestObject(guid=guid, job=harvest_job,
                                package_id=guid_to_package_id[guid],
                                extras=[HarvestObjectExtra(key='status',
                                                           value='delete')])

            # Mark the rest of this source's objects for this guid as not current (another source can
            # hold the same guid).
            model.Session.query(HarvestObject) \
                         .filter_by(guid=guid) \
                         .filter(HarvestObject.harvest_source_id == harvest_job.source.id) \
                         .update({'current': False}, False)
            obj.save()
            object_ids.append(obj.id)

        return object_ids

    def validate_config(self, source_config):
        if not source_config:
            return source_config

        source_config_obj = json.loads(source_config)
        if 'rdf_format' in source_config_obj:
            rdf_format = source_config_obj['rdf_format']
            if not isinstance(rdf_format, str):
                raise ValueError('rdf_format must be a string')
            supported_formats = RDFParser().supported_formats()
            if rdf_format not in supported_formats:
                raise ValueError('rdf_format should be one of: ' + ", ".join(supported_formats))

        if DROP_INVALID_VALUES_KEY in source_config_obj and not isinstance(source_config_obj[DROP_INVALID_VALUES_KEY], bool):
            raise ValueError('%s must be true or false' % DROP_INVALID_VALUES_KEY)

        # 'metadata_profile' (a metadata profile) or 'profile' (a raw RDF profile chain), not both
        try:
            resolve_source_profile(source_config_obj, p.toolkit.config, installed_rdf_profiles())
        except MetadataProfileError as e:
            raise ValueError(str(e))

        return source_config

    def _source_config(self, harvest_job):
        '''The config of the harvest source as a dict. Raises MetadataProfileError when it is not a JSON object.'''
        if not harvest_job.source.config:
            return {}
        try:
            source_config = json.loads(harvest_job.source.config)
        except ValueError as e:
            raise MetadataProfileError('The config of the harvest source is not valid JSON: %s' % e)
        if not isinstance(source_config, dict):
            raise MetadataProfileError('The config of the harvest source must be a JSON object')
        return source_config

    def _source_rdf_profiles(self, harvest_job, source_config=None):
        '''
        The RDF profile chain the source is parsed with: the one of its 'metadata_profile' (or its raw
        'profile' chain), else the one of the deployment's main profile.

        Raises MetadataProfileError, with no fallback to the main profile: that would change the shape
        of the data unnoticed. The chain is checked against the installed RDF profiles too, so one that
        is not installed is reported here and does not fail later in the parser.
        '''
        if source_config is None:
            source_config = self._source_config(harvest_job)
        resolved = resolve_source_profile(source_config, p.toolkit.config, installed_rdf_profiles())
        log.info('Harvest source %s is parsed with metadata profile %s (RDF profiles: %s)',
                 harvest_job.source.id, resolved.name or '-', ' '.join(resolved.rdf_profiles))
        return resolved.rdf_profiles

    def _source_profile_name(self, source_config):
        '''
        The metadata profile the datasets of the source are recorded with: its 'metadata_profile', else the
        deployment's main profile. None for a source with a raw 'profile' chain, or a deployment without
        metadata profiles: there is no profile to name.
        '''
        return resolve_source_profile(source_config, p.toolkit.config).name

    @guard_gather
    def gather_stage(self, harvest_job):

        log.debug('In DCATRDFHarvester gather_stage')

        try:
            source_config = self._source_config(harvest_job)
            rdf_format = source_config.get("rdf_format")
            rdf_profiles = self._source_rdf_profiles(harvest_job, source_config)
            profile_name = self._source_profile_name(source_config)
        except MetadataProfileError as e:
            # A raise here would crash the consumer, so report it on the job and harvest nothing
            self._save_gather_error(
                'Harvest source %s: %s' % (harvest_job.source.id, e), harvest_job
            )
            return []

        # Get file contents of first page
        next_page_url = harvest_job.source.url

        guids_in_source = []
        object_ids = []
        last_content_hash = None
        self._names_taken = []
        # RDF URI of a dataset series -> its id and name. It is kept over the pages of a paged source,
        # so a dataset on a later page can point at a series on an earlier page.
        series_mapping = {}

        while next_page_url:
            for harvester in p.PluginImplementations(IDCATRDFHarvester):
                next_page_url, before_download_errors = harvester.before_download(next_page_url, harvest_job)

                for error_msg in before_download_errors:
                    self._save_gather_error(error_msg, harvest_job)

                if not next_page_url:
                    return []

            content, rdf_format = self._get_content_and_type(next_page_url, harvest_job, 1, content_type=rdf_format)

            content_hash = hashlib.md5()
            if content:
                content_hash.update(content.encode('utf8'))

            if last_content_hash:
                if content_hash.digest() == last_content_hash.digest():
                    log.warning('Remote content was the same even when using a paginated URL, skipping')
                    break
            else:
                last_content_hash = content_hash

            # TODO: store content?
            for harvester in p.PluginImplementations(IDCATRDFHarvester):
                content, after_download_errors = harvester.after_download(content, harvest_job)

                for error_msg in after_download_errors:
                    self._save_gather_error(error_msg, harvest_job)

            if not content:
                return []

            try:
                # A source that drops the values CKAN rejects has them kept by the parser, so that import_stage can
                # leave them out and report them; without it a value that is not an integer is left out unreported
                parser = RDFParser(profiles=rdf_profiles or None, keep_invalid_values=drops_invalid_values(source_config))
            except RDFProfileException as e:
                # Raised here it would crash the consumer: report it on the job and harvest nothing
                self._save_gather_error('Harvest source %s: %s' % (harvest_job.source.id, e), harvest_job)
                return []

            try:
                parser.parse(content, _format=rdf_format)
            except RDFParserException as e:
                self._save_gather_error('Error parsing the RDF file: {0}'.format(e), harvest_job)
                return []

            for harvester in p.PluginImplementations(IDCATRDFHarvester):
                parser, after_parsing_errors = harvester.after_parsing(parser, harvest_job)

                for error_msg in after_parsing_errors:
                    self._save_gather_error(error_msg, harvest_job)

            if not parser:
                return []

            try:

                source_dataset = model.Package.get(harvest_job.source.id)

                object_ids += self._parse_and_collect(
                    parser.dataset_series(),
                    source_dataset,
                    harvest_job,
                    guids_in_source,
                    is_series=True,
                    series_mapping=series_mapping,
                    metadata_profile=profile_name,
                    problems=parser.problems,
                )

                object_ids += self._parse_and_collect(
                    parser.datasets(series_mapping),
                    source_dataset,
                    harvest_job,
                    guids_in_source,
                    is_series=False,
                    metadata_profile=profile_name,
                    problems=parser.problems,
                )
            except Exception as e:
                self._save_gather_error('Error when processsing dataset: %r / %s' % (e, traceback.format_exc()),
                                        harvest_job)
                return []

            # get the next page
            next_page_url = parser.next_page()

        # Check if some datasets need to be deleted
        object_ids_to_delete = self._mark_datasets_for_deletion(guids_in_source, harvest_job)

        object_ids.extend(object_ids_to_delete)

        return object_ids

    @guard_fetch
    def fetch_stage(self, harvest_object):
        # Nothing to do here
        return True

    @guard_import
    def import_stage(self, harvest_object):

        log.debug('In DCATRDFHarvester import_stage')

        status = self._get_object_extra(harvest_object, 'status')
        if status == 'delete':
            # Delete package
            context = {'model': model, 'session': model.Session,
                       'user': self._get_user_name(), 'ignore_auth': True}

            try:
                p.toolkit.get_action('package_delete')(context, {'id': harvest_object.package_id})
                log.info('Deleted package {0} with guid {1}'.format(harvest_object.package_id,
                                                                    harvest_object.guid))
            except p.toolkit.ObjectNotFound:
                log.info('Package {0} already deleted.'.format(harvest_object.package_id))

            return True

        if harvest_object.content is None:
            self._save_object_error('Empty content for object {0}'.format(harvest_object.id),
                                    harvest_object, 'Import')
            return False

        try:
            dataset = json.loads(harvest_object.content)
        except ValueError:
            self._save_object_error('Could not parse content for object {0}'.format(harvest_object.id),
                                    harvest_object, 'Import')
            return False

        is_series = dataset.get('type') == 'dataset_series'

        def flag_current():
            # Only this source's object is replaced: another source can hold the same guid
            previous_object = model.Session.query(HarvestObject) \
                                           .filter(HarvestObject.guid==harvest_object.guid) \
                                           .filter(HarvestObject.harvest_source_id==harvest_object.harvest_source_id) \
                                           .filter(HarvestObject.current == true()) \
                                           .first()

            # Flag previous object as not current anymore
            if previous_object:
                previous_object.current = False
                previous_object.add()

            # Flag this object as the current one
            harvest_object.current = True
            harvest_object.add()

        flag_current()

        context = {
            'user': self._get_user_name(),
            'return_id_only': True,
            'ignore_auth': True,
        }

        dataset = self.modify_package_dict(dataset, {}, harvest_object)

        # A dataset can only point at a series that exists. The series of a harvest are queued first, but with
        # several fetch consumers a dataset can be imported before its series: it is then imported without that
        # link, which is set when the series is imported
        pending_series = self._leave_out_missing_series(dataset) if not is_series else []

        # This source's own package for the guid, if any
        existing = self._find_existing_package(harvest_object.guid, harvest_object.harvest_source_id, is_series)
        existing_dataset = (
            p.toolkit.get_action('package_show')({}, {'id': existing.id}) if existing else None
        )

        source_config = {}
        try:
            source_config = json.loads(harvest_object.source.config or '{}')
        except ValueError:
            pass
        drop_invalid_values = drops_invalid_values(source_config)

        def store_dataset(action_name, before_retry):
            # Only a source that asked for it has the values CKAN rejects left out (and reported); otherwise a
            # ValidationError is reported as an error of the object and the dataset is not stored or updated
            action = p.toolkit.get_action(action_name)
            if not drop_invalid_values:
                action(context, dataset)
                return []
            return call_dropping_invalid_values(action, context, dataset, before_retry=before_retry)[1]

        def report_dropped_values(dropped):
            # One error per value, saved as soon as the dataset is stored, so it is kept when a later step fails. The
            # dataset is imported (the values are left out): the errors do not make the job fail.
            for message in object_error_messages(messages_for_drops(dropped, dataset)):
                self._save_object_error(message, harvest_object, 'Import')

        def save_reference(defer_constraints=False):
            # Save reference to the package on the object
            harvest_object.package_id = dataset['id']
            harvest_object.add()

            if defer_constraints:
                # Defer constraints and flush so the dataset can be indexed with
                # the harvest object id (on the after_show hook from the harvester
                # plugin)
                model.Session.execute(
                    sa.text('SET CONSTRAINTS harvest_object_package_id_fkey DEFERRED')
                )
                model.Session.flush()

        def redo_bookkeeping(defer_constraints=False):
            # CKAN rolls back when validation fails: that undoes the flags and the reference too
            flag_current()
            save_reference(defer_constraints)

        try:
            package_plugin = lib_plugins.lookup_package_plugin(dataset.get('type', None))
            if existing_dataset:
                package_schema = package_plugin.update_package_schema()
                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    package_schema = harvester.update_package_schema_for_update(package_schema)
                context['schema'] = package_schema

                # Don't change the dataset name even if the title has
                dataset['name'] = existing_dataset['name']
                dataset['id'] = existing_dataset['id']

                harvester_tmp_dict = {}

                # check if resources already exist based on their URI
                existing_resources =  existing_dataset.get('resources')
                resource_mapping = {r.get('uri'): r.get('id') for r in existing_resources if r.get('uri')}
                for resource in dataset.get('resources'):
                    res_uri = resource.get('uri')
                    if res_uri and res_uri in resource_mapping:
                        resource['id'] = resource_mapping[res_uri]

                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    harvester.before_update(harvest_object, dataset, harvester_tmp_dict)

                try:
                    if dataset:
                        save_reference()

                        report_dropped_values(store_dataset('package_update', redo_bookkeeping))
                    else:
                        log.info('Ignoring dataset %s' % existing_dataset['name'])
                        return 'unchanged'
                except p.toolkit.ValidationError as e:
                    self._save_object_error('Update validation Error: %s' % str(e.error_summary), harvest_object, 'Import')
                    return False

                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    err = harvester.after_update(harvest_object, dataset, harvester_tmp_dict)

                    if err:
                        self._save_object_error('RDFHarvester plugin error: %s' % err, harvest_object, 'Import')
                        return False

                log.info('Updated dataset %s' % dataset['name'])

            else:
                package_schema = package_plugin.create_package_schema()
                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    package_schema = harvester.update_package_schema_for_create(package_schema)
                context['schema'] = package_schema

                # We need to explicitly provide a package ID. A dataset series keeps the one it got
                # when it was gathered: the datasets of this harvest point at it.
                if not (is_series and dataset.get('id')):
                    dataset['id'] = str(uuid.uuid4())
                package_schema['id'] = [unicode_safe]

                harvester_tmp_dict = {}

                name = dataset['name']
                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    harvester.before_create(harvest_object, dataset, harvester_tmp_dict)

                try:
                    if dataset:
                        save_reference(defer_constraints=True)

                        report_dropped_values(
                            store_dataset('package_create', lambda: redo_bookkeeping(defer_constraints=True))
                        )
                    else:
                        log.info('Ignoring dataset %s' % name)
                        return 'unchanged'
                except p.toolkit.ValidationError as e:
                    self._save_object_error('Create validation Error: %s' % str(e.error_summary), harvest_object, 'Import')
                    return False

                for harvester in p.PluginImplementations(IDCATRDFHarvester):
                    err = harvester.after_create(harvest_object, dataset, harvester_tmp_dict)

                    if err:
                        self._save_object_error('RDFHarvester plugin error: %s' % err, harvest_object, 'Import')
                        return False

                log.info('Created dataset %s' % dataset['name'])

            if is_series:
                self._link_waiting_datasets(harvest_object, [dataset['id']], context)
            elif pending_series:
                self._wait_for_series(harvest_object, pending_series, context)

        except Exception as e:
            # The dataset was not stored, but this object already points at it (with the foreign key deferred):
            # undo that first, or saving the error fails the same way and the exception leaves the import
            model.Session.rollback()
            self._save_object_error('Error importing dataset %s: %r / %s' % (dataset.get('name', ''), e, traceback.format_exc()), harvest_object, 'Import')
            return False

        finally:
            model.Session.commit()

        return True

    @staticmethod
    def _existing_series(ids):
        '''Of these package ids, the ones of an active dataset series.'''
        if not ids:
            return set()
        rows = (
            model.Session.query(model.Package.id)
            .filter(model.Package.id.in_(ids))
            .filter(model.Package.type == 'dataset_series')
            .filter(model.Package.state == 'active')
        )
        return {row.id for row in rows}

    def _leave_out_missing_series(self, dataset):
        '''Removes from ``dataset['in_series']`` the series that do not exist. Returns their ids.'''
        linked = dataset.get('in_series')
        if not isinstance(linked, list) or not linked:
            return []
        existing = self._existing_series([i for i in linked if i])
        missing = [i for i in linked if i and i not in existing]
        if missing:
            kept = [i for i in linked if i in existing]
            if kept:
                dataset['in_series'] = kept
            else:
                dataset.pop('in_series')
        return missing

    def _wait_for_series(self, harvest_object, series_ids, context):
        '''Reports the links that could not be set, and keeps them for the import of the series.'''
        for series_id in series_ids:
            model.Session.add(HarvestObjectExtra(object=harvest_object, key=PENDING_SERIES_KEY, value=series_id))
        self._save_object_error(
            'Warning: imported without the link to the dataset series %s, which is not imported yet; the link is '
            'set when it is' % ', '.join(series_ids),
            harvest_object, 'Import'
        )
        # The series may have been imported while this dataset was
        self._link_waiting_datasets(harvest_object, series_ids, context)

    def _link_waiting_datasets(self, harvest_object, series_ids, context):
        '''Sets in_series on the datasets of this job that wait for one of these series, once it exists.'''
        try:
            for series_id in self._existing_series(series_ids):
                waiting = (
                    model.Session.query(HarvestObjectExtra)
                    .join(HarvestObject, HarvestObjectExtra.harvest_object_id == HarvestObject.id)
                    .filter(HarvestObjectExtra.key == PENDING_SERIES_KEY)
                    .filter(HarvestObjectExtra.value == series_id)
                    .filter(HarvestObject.harvest_job_id == harvest_object.harvest_job_id)
                    .filter(HarvestObject.package_id.isnot(None))
                    .all()
                )
                for extra in waiting:
                    package_id = extra.object.package_id
                    package = p.toolkit.get_action('package_show')({}, {'id': package_id})
                    linked = list(package.get('in_series') or [])
                    if series_id not in linked:
                        p.toolkit.get_action('package_patch')(
                            {**context, 'schema': None}, {'id': package_id, 'in_series': linked + [series_id]}
                        )
                    model.Session.delete(extra)
                    model.Session.commit()
                    log.info('Linked dataset %s to the dataset series %s', package_id, series_id)
        except Exception:
            # The next harvest of the source sets the link, as the series exists by then
            model.Session.rollback()
            log.exception('Could not set the link of the datasets waiting for the dataset series %s', series_ids)

    def _find_existing_package(self, guid, source_id, is_series=False):
        '''
        The active dataset (or dataset series) this source imported for the guid, or None. It is found
        through this source's harvest objects, not through the 'guid' extra, which two sources can share.
        '''
        imported = model.Session.query(HarvestObject.package_id).\
            filter(HarvestObject.guid == str(guid)).\
            filter(HarvestObject.harvest_source_id == source_id).\
            filter(HarvestObject.package_id.isnot(None))

        packages = model.Session.query(model.Package).\
            filter(model.Package.id.in_(imported)).\
            filter(model.Package.state == 'active')

        if is_series:
            packages = packages.filter(model.Package.type == 'dataset_series')
        else:
            packages = packages.filter(model.Package.type != 'dataset_series')

        existing = packages.first()
        if existing:
            return existing

        # No object of this source points at a dataset for the guid. That is the case of a source that was deleted
        # and created again, and of a source whose harvest history was cleared (ckan harvester source clear-history
        # without -k deletes every harvest object of the source and keeps its datasets): the dataset has the guid
        # extra and no active source imported it. Adopt it instead of creating a duplicate.
        # The only things left on such a dataset are the guid and its organization, so the organization has to
        # be the one of the source: a source of another organization that publishes the same URI is not the
        # successor of the old one and creates a dataset of its own.
        # Never taken over: a dataset that an active source imported, and a dataset of another organization.
        # A dataset that nobody imported and that has the guid in the organization of the source (made by hand,
        # or through the API) is indistinguishable from the first case and is adopted.
        # The guid extra is looked up as the harvesters do on every CKAN version (the package_extra table
        # before CKAN 2.12, the extras column of the package after it).
        with_the_guid = [row.id for row in self._read_datasets_from_db(str(guid))]
        if not with_the_guid:
            return None

        source = model.Package.get(source_id)
        organization = source.owner_org if source else None

        # The flag is nullable and defaults to True: only an explicit False is a deleted source
        of_active_sources = model.Session.query(HarvestObject.package_id).\
            join(HarvestSource, HarvestSource.id == HarvestObject.harvest_source_id).\
            filter(HarvestObject.package_id.isnot(None)).\
            filter(HarvestSource.active.isnot(False))
        orphans = model.Session.query(model.Package).\
            filter(model.Package.id.in_(with_the_guid)).\
            filter(model.Package.state == 'active').\
            filter(~model.Package.id.in_(of_active_sources))

        if organization:
            orphans = orphans.filter(model.Package.owner_org == organization)
        else:
            orphans = orphans.filter(sa.or_(model.Package.owner_org.is_(None), model.Package.owner_org == ''))

        if is_series:
            orphans = orphans.filter(model.Package.type == 'dataset_series')
        else:
            orphans = orphans.filter(model.Package.type != 'dataset_series')

        return orphans.first()

    def _parse_and_collect(
        self,
        items,
        source_dataset,
        harvest_job,
        guids_in_source,
        is_series=False,
        series_mapping=None,
        metadata_profile=None,
        problems=None,
    ):
        # problems, when given, is the parser's list of what the profiles did not read: the ones about an item are
        # saved on its object as errors and taken off the list
        # series_mapping, when given, is filled with the RDF URI -> id and name of each item
        # metadata_profile, when given, is recorded on each item as the extra 'metadata_profile': the profile the
        # item was harvested with, so a consumer can tell which model it follows without asking the source
        object_ids = []
        label = "dataset series" if is_series else "dataset"

        for item in items:
            # The parser parses one dataset per step, so the problems now on the list are this item's: they are taken
            # off here, before a skipped item (no GUID) could pass them on to the next one.
            item_problems = list(problems or [])
            if problems:
                del problems[:]
            original_title = item.get("title", label)
            if not item.get("name"):
                item["name"] = self._gen_new_name(original_title)

            if item["name"] in self._names_taken:
                suffix = len([i for i in self._names_taken if i.startswith(item["name"] + "-")]) + 1
                item["name"] = f"{item['name']}-{suffix}"

            self._names_taken.append(item["name"])

            if not item.get("owner_org") and source_dataset.owner_org:
                item["owner_org"] = source_dataset.owner_org

            guid = self._get_guid(item, source_url=source_dataset.url)
            if not guid:
                self._save_gather_error(f"Could not get a unique identifier for {label}: {item}", harvest_job)
                continue

            item.setdefault("extras", []).append({"key": "guid", "value": guid})
            if metadata_profile:
                item["extras"] = [e for e in item["extras"] if e.get("key") != METADATA_PROFILE_EXTRA]
                item["extras"].append({"key": METADATA_PROFILE_EXTRA, "value": metadata_profile})
            guids_in_source.append(guid)

            # Store the RDF URI -> id/name mapping before the object is saved, so a new series already
            # has its id when the datasets of this harvest point at it.
            if series_mapping is not None:
                series_uri = item.get("uri") or item.get("identifier")
                if series_uri:
                    # Try to find an existing active dataset series of this source
                    existing = self._find_existing_package(series_uri, harvest_job.source.id, is_series=True)

                    if existing:
                        item["name"] = existing.name
                    else:
                        item.setdefault("id", str(uuid.uuid4()))

                    series_mapping[str(series_uri)] = {
                        "id": existing.id if existing else item["id"],
                        "name": item["name"]
                    }

            obj = HarvestObject(guid=guid, job=harvest_job, content=json.dumps(item))
            obj.save()
            object_ids.append(obj.id)

            for message in object_error_messages(messages_for_parse_problems(item_problems, item)):
                self._save_object_error(message, obj, "Import")

        return object_ids
