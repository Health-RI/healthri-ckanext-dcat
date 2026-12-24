# ckanext-dcat

[![Tests](https://github.com/Health-RI/healthri-ckanext-dcat/actions/workflows/ci.yml/badge.svg)](https://github.com/Health-RI/healthri-ckanext-dcat/actions)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=Health-RI_healthri-ckanext-dcat&metric=coverage)](https://sonarcloud.io/summary/new_code?id=Health-RI_healthri-ckanext-dcat)

A [CKAN](https://github.com/ckan/ckan) extension that exposes and harvests dataset metadata as RDF using DCAT
and related vocabularies. It supports CKAN 2.10, 2.11 and 2.12.

This is the Health-RI fork of [ckan/ckanext-dcat](https://github.com/ckan/ckanext-dcat), maintained by Stichting Health-RI.

## Documentation

The user guide is [docs/index.md](docs/index.md). It covers installation, configuration, endpoints,
profiles and the harvester. The site is built with mkdocs from `mkdocs.yml`. This fork does not publish
the site; the upstream one is at <https://docs.ckan.org/projects/ckanext-dcat>.

## Installation

From a checkout, in the CKAN virtualenv:

    pip install -e .

Then enable the plugins as described in [Getting started](docs/getting-started.md).

## Running the tests

    pip install -e '.[dev]'
    pytest --ckan-ini=test.ini ckanext/dcat/tests

Some tests need ckanext-harvest, ckanext-scheming and ckanext-fluent installed.

## Translations

Dependencies and packaging live in `pyproject.toml`; the message extraction mapping is in `babel.cfg`.
From the repository root, with the `ckan` extractor available (it is installed with the extension):

    pybabel extract -F babel.cfg -k "translate isPlural" -c TRANSLATORS: --width 80 -o ckanext/dcat/i18n/ckanext-dcat.pot .
    pybabel update -D ckanext-dcat -i ckanext/dcat/i18n/ckanext-dcat.pot -d ckanext/dcat/i18n
    pybabel compile -D ckanext-dcat -d ckanext/dcat/i18n

For a new language, use `pybabel init -D ckanext-dcat -i ckanext/dcat/i18n/ckanext-dcat.pot -d ckanext/dcat/i18n -l <code>`
instead of `update`.

## Releasing

Releases are made by hand from the Actions tab; the version is never edited by hand on `main`.

1. Actions > Release > Run workflow, on `main`.
2. Pick `bump` (patch, minor or major). The new version is the latest `vX.Y.Z` tag with that part raised.
   The first release is 1.0.0.
3. To check the version and the release commit without publishing anything, tick `dry_run` first.

The workflow refuses to run unless the `test-summary` check passed on the commit. It writes the version into
`version` in `pyproject.toml` on a release commit, tags that commit `vX.Y.Z` and creates the GitHub release with
generated notes. The release commit is reachable only from the tag; `main` is not changed.

## Acknowledgements

Work on ckanext-dcat has been made possible in part by:

* the Government of Sweden and Vinnova, as part of work on [Öppnadata.se](http://oppnadata.se), the Swedish Open Data Portal.
* [FIWARE](https://www.fiware.org), a project funded by the European Commission to integrate different technologies to offer connected cloud services from a single platform.

If you can fund new developments or contribute please get in touch.

## Copying and License

This material is copyright (c) Open Knowledge.

It is open and licensed under the GNU Affero General Public License (AGPL) v3.0 whose full text may be found at:

http://www.fsf.org/licensing/licenses/agpl-3.0.html
