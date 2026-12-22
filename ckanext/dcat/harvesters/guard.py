# SPDX-FileCopyrightText: 2026 Stichting Health-RI
#
# SPDX-License-Identifier: AGPL-3.0-only

"""
Stage guards for the harvesters: an exception of a stage is recorded with harvest's own helpers and does not reach the
consumer. A consumer that dies on a raise leaves its job without an error, and the job then finishes as if nothing was
wrong.

* ``gather_stage`` that raises: the failure is a gather error of the job, the objects it made are removed (as harvest does
  for a raise) and the stage returns no objects. The job then finishes with the gather error.
* ``fetch_stage`` / ``import_stage`` that raise: the failure is an object error of the object, and the stage returns False
  (the object becomes ERROR; the job goes on with the others).
"""

import functools
import logging

log = logging.getLogger(__name__)
MAX_ERROR = 200


def error_text(error):
    text = "%s: %s" % (type(error).__name__, " ".join(str(error).split()))
    return text if len(text) <= MAX_ERROR else text[: MAX_ERROR - 3] + "..."


def _drop_gather_objects(harvest_job):
    from ckan import model
    from ckanext.harvest.model import HarvestObject

    for obj in model.Session.query(HarvestObject).filter(HarvestObject.harvest_job_id == harvest_job.id).all():
        model.Session.delete(obj)
    model.Session.commit()


def guard_gather(method):
    @functools.wraps(method)
    def wrapper(self, harvest_job, *args, **kwargs):
        try:
            return method(self, harvest_job, *args, **kwargs)
        except Exception as error:
            log.warning("gather of job %s failed: %s", harvest_job.id, error_text(error))
            self._save_gather_error("Gather stage failed: %s" % error_text(error), harvest_job)
            _drop_gather_objects(harvest_job)
            return []

    return wrapper


def guard_object_stage(stage):
    def decorator(method):
        @functools.wraps(method)
        def wrapper(self, harvest_object, *args, **kwargs):
            try:
                return method(self, harvest_object, *args, **kwargs)
            except Exception as error:
                log.warning("%s of object %s failed: %s", stage, harvest_object.id, error_text(error))
                self._save_object_error("%s stage failed: %s" % (stage, error_text(error)), harvest_object, stage)
                return False

        return wrapper

    return decorator


guard_fetch = guard_object_stage("Fetch")
guard_import = guard_object_stage("Import")
