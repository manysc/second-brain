"""Sanity-checks the raw extraction fixtures and how the extract source (S3 + the extraction parser) turns
them into ExtractedMeeting values. moto stands in for SeaweedFS; no database is involved."""
import json
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ResponseStreamingError
from moto import mock_aws

from app.application.exceptions import ExtractSourceUnavailable, MalformedExtract
from app.domain.value_objects.extraction import ExtractedMeeting
from app.infrastructure.external_services import s3_storage as s3_store
from app.infrastructure.external_services.extraction_parser import parse_single_extract
from app.infrastructure.external_services.s3_storage import S3ExtractSource


def _parse_single(key: str) -> ExtractedMeeting:
    """A file known to hold exactly one meeting."""
    return parse_single_extract(key, s3_store.fetch_object_text(key))


def _parse(key: str) -> list[ExtractedMeeting]:
    """Whatever the file holds, as ingestion reads it."""
    return S3ExtractSource().load(key)

DATA_DIR = Path(__file__).resolve().parent / "fixtures"
BUCKET = "test-bucket"
PREFIX = "meetings/"

EXPECTED_COUNTS = {"ideas": 2, "decisions": 5, "actions": 10, "questions": 7, "review_candidates": 4}
EXPECTED_RELATIONS = [
    ("A-007", "I-002"),
    ("D-001", "A-002"),
    ("D-001", "Q-001"),
    ("D-004", "A-001"),
    ("D-004", "A-009"),
    ("D-004", "A-010"),
]


def _raw_data(filename: str = "synthetic-extract.json") -> dict:
    original = (DATA_DIR / filename).read_text(encoding="utf8").strip()
    repaired = original if original.startswith("{") else f"{{{original}}}"
    return json.loads(repaired)


def test_candidate_counts_match_expected():
    raw = _raw_data()
    for key, count in EXPECTED_COUNTS.items():
        assert len(raw[key]) == count, f"{key}: expected {count}, got {len(raw[key])}"


def test_related_candidate_links_are_preserved():
    raw = _raw_data()
    all_candidates = [*raw["ideas"], *raw["decisions"], *raw["actions"], *raw["questions"]]
    by_id = {candidate["candidate_id"]: candidate for candidate in all_candidates}
    for source_id, target_id in EXPECTED_RELATIONS:
        assert target_id in by_id[source_id]["related_candidate_ids"], f"{source_id} -> {target_id} missing"


def test_ambiguous_due_dates_are_not_fabricated():
    raw = _raw_data()
    all_candidates = [*raw["ideas"], *raw["decisions"], *raw["actions"], *raw["questions"]]
    by_id = {candidate["candidate_id"]: candidate for candidate in all_candidates}
    assert by_id["A-009"]["due_date"] == "2026-08-25"
    assert by_id["A-010"]["due_date"] is None


def test_review_candidates_are_neither_promoted_nor_lost():
    raw = _raw_data()
    assert len(raw["review_candidates"]) == 4


@pytest.fixture
def s3_env(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("S3_BUCKET", BUCKET)
    monkeypatch.setenv("S3_PREFIX", PREFIX)
    # moto only intercepts requests that match a real AWS endpoint pattern
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://s3.amazonaws.com")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    s3_store.clear_client_cache()
    yield
    s3_store.clear_client_cache()


def _upload(client, filename: str) -> None:
    client.upload_file(str(DATA_DIR / filename), BUCKET, f"{PREFIX}{filename}")


def test_parse_meeting_from_s3_normalizes_the_same_counts(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-extract.json")

        keys = s3_store.list_extract_keys()
        assert len(keys) == 1
        meeting = _parse_single(keys[0])
        assert len(meeting.items) == sum(
            EXPECTED_COUNTS[key] for key in ("ideas", "decisions", "actions", "questions")
        )
        assert len(meeting.review_candidates) == EXPECTED_COUNTS["review_candidates"]


def test_parse_meeting_from_s3_derives_unique_ids_from_s3_key_when_source_ids_collide(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        # these fixtures share/omit meeting_id in their own JSON (real data-quality issue)
        _upload(client, "synthetic-sync-a.json")
        _upload(client, "synthetic-sync-b.json")

        meetings = [_parse_single(key) for key in s3_store.list_extract_keys()]
        assert len(meetings) == 2
        assert meetings[0].id != meetings[1].id

        all_ids = [item.id for meeting in meetings for item in meeting.items]
        assert len(all_ids) == len(set(all_ids))


def test_parse_meetings_from_s3_handles_multi_meeting_bundle(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-bundle-extract.json")

        keys = s3_store.list_extract_keys()
        assert len(keys) == 1
        meetings = _parse(keys[0])
        assert len(meetings) == 2
        assert meetings[0].id != meetings[1].id
        assert all(meeting.id.startswith("synthetic-bundle-extract-") for meeting in meetings)

        all_ids = [item.id for meeting in meetings for item in meeting.items]
        assert len(all_ids) == len(set(all_ids))


def test_parse_meetings_from_s3_returns_single_meeting_for_non_bundle_files(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-extract.json")

        keys = s3_store.list_extract_keys()
        meetings = _parse(keys[0])
        assert len(meetings) == 1
        assert meetings[0].id == _parse_single(keys[0]).id


def test_parse_meetings_from_s3_defaults_null_source_url_to_the_filename(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-null-source-url.json")

        keys = s3_store.list_extract_keys()
        meetings = _parse(keys[0])
        assert len(meetings) == 1
        assert meetings[0].source_url == "synthetic-null-source-url.json"


def test_parse_meetings_from_s3_accepts_a_null_meeting_id(s3_env):
    """The extraction tool sometimes emits `"meeting_id": null`; identity comes from the S3 key anyway."""
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-null-meeting-id.json")

        keys = s3_store.list_extract_keys()
        meetings = _parse(keys[0])
        assert len(meetings) == 1
        assert meetings[0].id == "synthetic-null-meeting-id"
        assert len(meetings[0].items) == 1


def test_parse_meetings_from_s3_finds_bundle_entries_under_any_list_key(s3_env):
    """The extraction tool isn't stable about naming its bundle's list of per-meeting entries
    ("extractions" vs "meetings" seen in practice) or repeating schema_version on each entry, so
    detection must be structural, not tied to one wrapper key or a required schema_version."""
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-bundle-meetings-key.json")

        keys = s3_store.list_extract_keys()
        assert len(keys) == 1
        meetings = _parse(keys[0])
        assert len(meetings) == 2
        assert meetings[0].id != meetings[1].id
        assert all(meeting.id.startswith("synthetic-bundle-meetings-key-") for meeting in meetings)

        all_ids = [item.id for meeting in meetings for item in meeting.items]
        assert len(all_ids) == len(set(all_ids))


def test_parse_meetings_from_s3_raises_a_clear_error_for_unrecognized_files(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-unrecognized.json")

        keys = s3_store.list_extract_keys()
        with pytest.raises(MalformedExtract, match="not a recognized single-meeting or bundle extraction file") as raised:
            _parse(keys[0])
        # names why the file failed as a single meeting, not just that it isn't recognized
        assert "meeting: Field required" in str(raised.value)


def test_parse_meetings_from_s3_splits_a_flattened_register_by_embedded_source_meeting(s3_env):
    """A single-meeting-shaped file can still be a flattened export of several real meetings,
    recoverable only from a "source meeting MTG-... (date, ...)" annotation in each candidate's
    evidence.context. Candidates without that annotation (e.g. review_candidates) can't be
    attributed to a source meeting, so they land in one extra "<key>-review" record instead of
    being dropped."""
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-flattened-register.json")

        keys = s3_store.list_extract_keys()
        assert len(keys) == 1
        meetings = _parse(keys[0])
        assert len(meetings) == 3

        dated = [m for m in meetings if m.id.endswith("-review") is False]
        review_only = next(m for m in meetings if m.id.endswith("-review"))

        assert [m.date for m in dated] == ["2026-07-01", "2026-07-08"]
        assert all(len(m.items) == 3 for m in dated)  # 1 decision + 1 action + 1 question each
        assert all(m.review_candidates == () for m in dated)
        assert all(m.title == "Synthetic 1:1 Meeting Register" for m in dated)

        assert review_only.items == ()
        assert len(review_only.review_candidates) == 2
        assert review_only.title == "Synthetic 1:1 Meeting Register"

        all_ids = [item.id for meeting in meetings for item in meeting.items]
        assert len(all_ids) == len(set(all_ids))


def test_parse_meetings_from_s3_returns_single_meeting_when_no_candidate_is_tagged(s3_env):
    """A genuine single meeting (ordinary evidence.context, no embedded source-meeting tags) must
    not be affected by the flattened-register split."""
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-extract.json")

        keys = s3_store.list_extract_keys()
        meetings = _parse(keys[0])
        assert len(meetings) == 1


def test_parse_meetings_from_s3_raises_for_a_partially_tagged_flattened_register(s3_env):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        _upload(client, "synthetic-partially-flattened.json")

        keys = s3_store.list_extract_keys()
        with pytest.raises(MalformedExtract, match="lack the 'source meeting' annotation"):
            _parse(keys[0])



def test_a_response_stream_broken_mid_read_reports_the_source_as_unavailable(monkeypatch):
    # SeaweedFS right after a restart: the object is listed, but its body breaks off before the volume server
    # registers. Reporting it as unavailable lets the startup ingest retry instead of giving up.
    def broken_read(key):
        raise ResponseStreamingError(error="Connection broken: IncompleteRead(0 bytes read, 402812 more expected)")

    monkeypatch.setattr(s3_store, "fetch_object_text", broken_read)
    with pytest.raises(ExtractSourceUnavailable):
        S3ExtractSource().load("meetings/any.json")
