"""
What a harvest records about a dataset it did not fully read or store: the message of one problem, the guards of the
stages. Pure Python: the guards get the harvest's helpers replaced by recorders.
"""

from types import SimpleNamespace

from ckanext.dcat import problems
from ckanext.dcat.harvesters import guard
from ckanext.dcat.problems import Problem, messages_for_parse_problems, object_error_messages, problem_message

DATASET = {"title": "Cohort registry", "uri": "https://example.org/d/1", "resources": [
    {"title": "Export", "uri": "https://example.org/d/1/export"},
]}


def test_message_shape():
    message = problem_message("Cohort registry", "dataset", "https://example.org/d/1", "issued", "Invalid date", "2026-13")
    assert message == (
        "Cohort registry | dataset https://example.org/d/1 | property issued | Invalid date (value 2026-13)"
    )


def test_message_without_a_value_has_no_value_part():
    message = problem_message("t", "dataset", "u", "p", "not an IRI")
    assert message.endswith("| not an IRI")


def test_long_parts_are_cut_and_the_message_stays_at_300():
    message = problem_message("t" * 400, "dataset", "u" * 400, "p" * 400, "r" * 400, "v" * 400)
    assert len(message) <= problems.MAX_MESSAGE
    assert "(value " + "v" * 60 not in message  # the value is cut before 60 characters


def test_a_parse_problem_about_a_resource_names_the_distribution():
    records = [
        Problem("https://example.org/d/1/export", None, "size", "not an integer", "large"),
        Problem("https://example.org/d/1", None, "numberOfRecords", "not an integer", "lots"),
        Problem("https://example.org/other", None, "title", "x", None),
    ]
    messages = messages_for_parse_problems(records, DATASET)
    assert messages[0].startswith("Cohort registry | distribution https://example.org/d/1/export | property size")
    assert messages[1].startswith("Cohort registry | dataset https://example.org/d/1 | property numberOfRecords")
    assert messages[2].startswith("Cohort registry | dataset https://example.org/other | property title")


def test_a_dataset_without_problems_has_no_messages():
    assert messages_for_parse_problems([], DATASET) == []


def test_identical_messages_are_saved_once():
    messages = ["a | dataset x | property p | r", "a | dataset x | property p | r", "b"]
    assert object_error_messages(messages) == ["a | dataset x | property p | r", "b"]


def test_more_than_the_cap_gives_the_cap_and_one_count_message():
    messages = [f"m{i}" for i in range(problems.MAX_OBJECT_ERRORS + 7)]
    saved = object_error_messages(messages)
    assert saved[: problems.MAX_OBJECT_ERRORS] == messages[: problems.MAX_OBJECT_ERRORS]
    assert saved[-1] == "7 more dropped values"
    assert len(saved) == problems.MAX_OBJECT_ERRORS + 1


def test_at_the_cap_there_is_no_count_message():
    messages = [f"m{i}" for i in range(problems.MAX_OBJECT_ERRORS)]
    assert object_error_messages(messages) == messages


class Recorder:
    """A harvester with the harvest helpers recorded."""

    def __init__(self):
        self.gather_errors = []
        self.object_errors = []

    def _save_gather_error(self, message, job):
        self.gather_errors.append(message)

    def _save_object_error(self, message, obj, stage):
        self.object_errors.append((message, stage))


def test_a_gather_that_raises_is_a_gather_error_and_returns_no_objects(monkeypatch):
    monkeypatch.setattr(guard, "_drop_gather_objects", lambda job: None)

    class Harvester(Recorder):
        @guard.guard_gather
        def gather_stage(self, harvest_job):
            raise RuntimeError("source is down")

    harvester = Harvester()
    result = harvester.gather_stage(SimpleNamespace(id="job-1"))

    assert result == []
    assert harvester.gather_errors == ["Gather stage failed: RuntimeError: source is down"]


def test_an_import_that_raises_is_an_object_error_of_stage_import_and_returns_false():
    class Harvester(Recorder):
        @guard.guard_import
        def import_stage(self, harvest_object):
            raise ValueError("bad graph")

    harvester = Harvester()
    result = harvester.import_stage(SimpleNamespace(id="object-1"))

    assert result is False
    ((message, stage),) = harvester.object_errors
    assert stage == "Import" and message == "Import stage failed: ValueError: bad graph"


def test_a_fetch_that_raises_is_an_object_error_of_stage_fetch():
    class Harvester(Recorder):
        @guard.guard_fetch
        def fetch_stage(self, harvest_object):
            raise ConnectionError("timeout")

    harvester = Harvester()
    assert harvester.fetch_stage(SimpleNamespace(id="object-1")) is False
    assert harvester.object_errors[0][1] == "Fetch"


def test_the_guard_keeps_a_normal_result_and_the_error_text_is_capped():
    class Harvester(Recorder):
        @guard.guard_import
        def import_stage(self, harvest_object):
            return True

        @guard.guard_fetch
        def fetch_stage(self, harvest_object):
            raise ValueError("x" * 1000)

    harvester = Harvester()
    assert harvester.import_stage(SimpleNamespace(id="o")) is True
    harvester.fetch_stage(SimpleNamespace(id="o"))
    assert len(harvester.object_errors[0][0]) <= 220
