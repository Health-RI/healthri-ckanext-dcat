## RDF DCAT harvester

The [RDF parser](writing-profiles.md#rdf-dcat-parser) is integrated into a harvester,
to allow automatic import of datasets from remote sources. To enable the RDF harvester, add the `harvest` and `dcat_rdf_harvester` plugins to your CKAN configuration file (you will also need to install [ckanext-harvest](https://github.com/ckan/ckanext-harvest)):

    ckan.plugins = ... harvest dcat_rdf_harvester

The harvester will download the remote file, extract all datasets using the parser and create or update actual CKAN datasets based on that.
It will also handle deletions, i.e. if a dataset is not present any more in the DCAT dump anymore it will get deleted from CKAN.

The harvester will look at the `content-type` HTTP header field to determine the used RDF format. Any format understood by the [RDFLib](https://rdflib.readthedocs.org/en/stable/plugin_parsers.html) library can be parsed. It is possible to override this functionality and provide a specific format using the harvester configuration. This is useful when the server does not return the correct `content-type` or when harvesting a file on the local file system without a proper extension. The harvester configuration is a JSON object that you fill into the harvester configuration form field.

    {"rdf_format":"text/turtle"}

### Profile of a harvest source

The RDF profiles a source is parsed with come from its config, in one of these ways:

* `metadata_profile`: the name of a metadata profile enabled in
  [`ckanext.dcat.metadata_profiles`](configuration.md#ckanextdcatmetadata_profiles). The profile's
  RDF profiles are used.
* `profile`: a space-separated chain of RDF profile names, an explicit override for a deployment
  without metadata profiles.

Setting both keys is an error. The harvester checks the keys when the source is saved and again
when it runs. A source with neither key uses the main metadata profile
([`ckanext.dcat.metadata_profiles.main`](configuration.md#ckanextdcatmetadata_profilesmain)), or
[`ckanext.dcat.rdf.profiles`](configuration.md#ckanextdcatrdfprofiles) when no metadata profiles
are configured.

    {"metadata_profile": "profile_a"}

### Maximum file size

The default max size of the file (for each HTTP response) to harvest is actually 50 MB. The size can be customised by setting the configuration option [`ckanext.dcat.max_file_size`](configuration.md#ckanextdcatmax_file_size) in your CKAN configuration file.

### Transitive harvesting

In transitive harvesting (i.e., when you harvest a catalog A, and a catalog X harvests your catalog), you may want to provide the original catalog info for each harvested dataset.

By setting the configuration option [`ckanext.dcat.expose_subcatalogs`](configuration.md#ckanextdcatexpose_subcatalogs) to true in your ini file, you'll enable the storing and publication of the source catalog for each harvested dataset.

The information contained in the harvested `dcat:Catalog` node will be stored as extras into the harvested datasets.
When serializing, your Catalog will expose the harvested Catalog using the `dct:hasPart` relation. This means that your catalog will have this structure:

- `dcat:Catalog` (represents your current catalog)
  - `dcat:dataset` (1..n, the dataset created within your catalog)
  - `dct:hasPart`
     - `dcat:Catalog` (info of one of the harvested catalogs)
        - `dcat:dataset` (dataset in the harvested catalog)
  - `dct:hasPart`
     - `dcat:Catalog` (info of one of another harvester catalog)
     ...


### Datasets of a source

Each harvest source owns its datasets and dataset series. The harvester finds the dataset of a `guid` through the
harvest objects of that source, so two sources that publish the same dataset URI each keep their own dataset and
neither overwrites the other.

A source can lose its harvest objects while its datasets stay: when it is deleted and created again (CKAN only flags a
deleted source as inactive, and keeps its objects, but the new source has none of them), and when its history is cleared
(`ckan harvester source clear-history` without `-k`, or the `harvest_source_job_history_clear` action, deletes every harvest
object of the source and keeps its datasets; without a source id it does this for all sources). In both cases the
harvester adopts a dataset instead of creating it a second time when the dataset has the `guid` as an extra, **belongs to the
organization of the source**, and no active source imported it. Adopting means the next harvest updates it.

Never adopted: a dataset that an active source imported, and a dataset of another organization, so an unrelated source that
publishes the same URI creates a dataset of its own. Note that a dataset made by hand or through the API in the same
organization, with the same `guid` extra and never imported by a source, cannot be told from a dataset whose history was
cleared, and is adopted too.

### Dataset series

A dataset that points at a dataset series of the same source (`dcat:inSeries`) is linked to it. The harvester queues
the series of a harvest before its datasets, but with more than one fetch consumer a dataset can be imported before
its series. The dataset is then imported without the link, and the harvest object gets one error that says so
("Warning: imported without the link to the dataset series ..."); the link is set as soon as the series is imported.
The error stays on the object: it records that the import was in this order, not that the link is missing. This
does not depend on `drop_invalid_values`. A series is found by the `uri` (or `identifier`) field of its schema, so a
schema that has neither field cannot link a dataset to a series of the same harvest.

### The profile of a dataset

Each dataset and dataset series the harvester gathers gets the extra `metadata_profile`: the metadata profile its
source was parsed with (the `metadata_profile` key of the source, else the deployment's main profile). A source with a
raw `profile` chain, or a deployment that configures no metadata profiles, names no profile, so nothing is recorded.
The value follows the source at every harvest, so a source that is given another profile re-records its datasets with
it as they are harvested again. A consumer that has to know which model a dataset follows, without asking its source,
reads this extra; datasets harvested before it existed do not carry it.

### Values CKAN rejects

By default a dataset with a value that the dataset schema does not accept (a version longer than the schema allows, a
malformed email) is rejected, as in CKAN: the error is saved on the harvest object and the dataset that is already
there keeps its last good version.

A source can ask for the dataset to be imported anyway, without that value. Set `drop_invalid_values` (`true` or
`false`, nothing else is accepted) in the config of the source:

    {"drop_invalid_values": true}

The harvester then imports the dataset without that value and saves one error on the harvest object that names each
value it left out and what CKAN said about it (it starts with "Warning: imported without the invalid value"). Of a list
of values only the items that the message quotes are left out, when it quotes any; if the dataset does not validate
then, the whole list is left out. A value of a required field (`name`, `title`, `owner_org`) is never dropped: the
dataset is then rejected.

Be aware that a dropped value also replaces the stored one: when a later harvest of the source leaves out a value that
was valid before, the dataset loses it. ckanext-harvest has no warning level, so such a dataset is imported but counts
as one with an error in the status of the job and in the error emails.

A value that is not an integer (a number of records, a byte size) is always left out of a harvested dataset; it is only
reported when the source sets `drop_invalid_values`. A parser keeps such a value only when it is created with
`RDFParser(keep_invalid_values=True)`, which the RDF harvester does for such a source. Any other caller gets the value
left out, as before. A harvester of your own that imports through
[`call_dropping_invalid_values`](https://github.com/Health-RI/healthri-ckanext-dcat/blob/main/ckanext/dcat/harvesters/invalid_values.py)
should create its parser that way.

### Upgrading

- A source whose config has a `profile` key that was ignored before (the harvester always used the default profiles)
  is now parsed with that chain. Remove the key, or use `metadata_profile`, if that is not what you want.
- A source that names a metadata profile or RDF profiles that are not enabled or not installed fails its job with a
  gather error. It is not parsed with another profile.

### Extending the RDF harvester

The DCAT RDF harvester has plugin hooks that allow to modify its behaviour from other extensions. These can be used by extensions implementing
the `IDCATRDFHarvester` interface. It provides the following methods:

* `before_download` and `after_download`: called just before and after retrieving the remote file, and can be used for instance to validate the contents.
* `update_session`: called before making the remote requests to update the `requests` session object, useful to add additional headers or for setting client certificates. Check the [`requests` documentation](http://docs.python-requests.org/en/master/user/advanced/#session-objects) for details.
* `before_create` / `after_create`: called before and after the `package_create` action has been performed
* `before_update` / `after_update`: called before and after the `package_update` action has been performed
* `after_parsing`: Called just after the content from the remote RDF file has been parsed

To know more about these methods, please check the source of [`ckanext-dcat/ckanext/dcat/interfaces.py`](https://github.com/Health-RI/healthri-ckanext-dcat/blob/main/ckanext/dcat/interfaces.py).

## JSON DCAT harvester (deprecated)

!!! Warning
    The DCAT JSON harvester is not maintained and will be removed in future versions

The DCAT JSON harvester supports importing JSON objects that are based on DCAT terms but are not defined as JSON-LD. The exact format for these JSON files
is the one described in the [spec.dataportals.org](http://spec.dataportals.org/#datasets-serialization-format) site. There are example files in the `examples/ckan` folder.

To enable the JSON harvester, add the `dcat_json_harvester` plugin to your CKAN configuration file:

    ckan.plugins = ... dcat_json_harvester
