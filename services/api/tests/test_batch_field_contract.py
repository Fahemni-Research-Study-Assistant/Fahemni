"""Durable extraction instructions, idempotency and experiment-role mapping."""

from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from app.extraction.builder import MAX_FIELDS
from app.main import app
from app.models import Job
from app.services import workflow_store as store
from app.workflow_models import BatchRun, WorkflowJob
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from test_workflow_persistence import (  # noqa: F401
    batch,
    claim,
    extraction,
    owned,
    workflow_fixture,
)


def url(workflow):
    return f"/collections/{workflow['collection_id']}/batches"


def payload(workflow):
    return {
        "request_key": uuid4().hex,
        "paper_ids": [p["paper_id"] for p in workflow["papers"]],
        "fields": [
            {"field_id": "dataset", "description": "Dataset used for evaluation"},
            {"field_id": "optimizer", "description": "Optimizer used during training"},
        ],
    }


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "empty",
        "duplicate",
        "trimmed_duplicate",
        "no_description",
        "blank_description",
        "blank_id",
        "wrong_type",
        "unknown_property",
        "too_many",
        "reserved_prefix",
    ],
)
def test_bad_definitions_do_not_create_batch(client, workflow, db, problem):
    body = payload(workflow)
    if problem == "missing":
        body.pop("fields")
    if problem == "empty":
        body["fields"] = []
    if problem == "duplicate":
        body["fields"].append(body["fields"][0])
    if problem == "trimmed_duplicate":
        body["fields"].append({"field_id": " dataset ", "description": "Other"})
    if problem == "no_description":
        body["fields"][0].pop("description")
    if problem == "blank_description":
        body["fields"][0]["description"] = "   "
    if problem == "blank_id":
        body["fields"][0]["field_id"] = " "
    if problem == "wrong_type":
        body["fields"] = "dataset"
    if problem == "unknown_property":
        body["fields"][0]["arbitrary"] = True
    if problem == "too_many":
        body["fields"] = [{"field_id": str(i), "description": "Field"} for i in range(9)]
    if problem == "reserved_prefix":
        body["fields"][0]["field_id"] = "exp1.dataset"
    assert client.post(url(workflow), json=body).status_code == 422
    assert db.scalar(select(BatchRun).where(BatchRun.request_key == body["request_key"])) is None


@pytest.mark.parametrize("count", [1, 8])
def test_supported_field_counts_are_saved(client, workflow, count):
    body = payload(workflow)
    body["fields"] = [
        {"field_id": f"field{i}", "description": f"Extract field {i}"} for i in range(count)
    ]
    response = client.post(url(workflow), json=body)
    assert response.status_code == 201, response.text
    saved = client.get(url(workflow) + "/" + response.json()["batch_id"]).json()
    assert saved["fields"] == body["fields"]
    assert all(job["fields"] == body["fields"] for job in saved["jobs"])


def test_ninth_requested_field_is_rejected_without_creating_jobs(client, workflow, db):
    body = payload(workflow)
    body["fields"] = [
        {"field_id": f"field{i}", "description": "Extract this field"} for i in range(9)
    ]
    counts = [db.scalar(select(func.count()).select_from(model)) for model in (Job, WorkflowJob)]
    response = client.post(url(workflow), json=body)
    assert response.status_code == 422, response.text
    assert any(error["loc"] == ["body", "fields"] for error in response.json()["detail"])
    assert db.scalar(select(BatchRun).where(BatchRun.request_key == body["request_key"])) is None
    assert [
        db.scalar(select(func.count()).select_from(model)) for model in (Job, WorkflowJob)
    ] == counts


def test_openapi_separates_requested_fields_from_extracted_results():
    schemas = app.openapi()["components"]["schemas"]
    assert schemas["BatchWrite"]["properties"]["fields"]["maxItems"] == MAX_FIELDS == 8
    assert schemas["ExtractionWrite"]["properties"]["fields"]["maxItems"] == 200


def test_definitions_are_available_to_every_child_and_claim(client, workflow, db):
    body = payload(workflow)
    body["fields"][0]["description"] = "مجموعة البيانات المستخدمة للتقييم"
    response = client.post(url(workflow), json=body)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["fields"] == body["fields"]
    for job in record["jobs"]:
        assert job["fields"] == body["fields"]
        assert client.get(f"/workflow-jobs/{job['job_id']}").json()["fields"] == body["fields"]
        assert claim(client, job["job_id"])["fields"] == body["fields"]
    db.expunge_all()
    assert db.get(BatchRun, record["batch_id"]).fields == body["fields"]
    assert client.get(url(workflow) + "/" + record["batch_id"]).json()["fields"] == body["fields"]
    assert client.put(url(workflow) + "/" + record["batch_id"], json=body).status_code == 405


@pytest.mark.parametrize("change", ["description", "field_id", "order"])
def test_same_key_with_changed_fields_conflicts(client, workflow, change):
    body = payload(workflow)
    first = client.post(url(workflow), json=body).json()
    assert client.post(url(workflow), json=body).json()["batch_id"] == first["batch_id"]
    changed = deepcopy(body)
    if change == "description":
        changed["fields"][0]["description"] = "Different extraction instruction"
    if change == "field_id":
        changed["fields"][0]["field_id"] = "model"
    if change == "order":
        changed["fields"].reverse()
    assert client.post(url(workflow), json=changed).status_code == 409
    assert client.get(url(workflow) + "/" + first["batch_id"]).json()["fields"] == body["fields"]


def test_different_batches_keep_their_own_definitions(client, workflow):
    first = payload(workflow)
    second = {
        **payload(workflow),
        "fields": [{"field_id": "model", "description": "Architecture used"}],
    }
    a = client.post(url(workflow), json=first).json()
    b = client.post(url(workflow), json=second).json()
    assert (
        client.get(f"/workflow-jobs/{a['jobs'][0]['job_id']}").json()["fields"] == first["fields"]
    )
    assert (
        client.get(f"/workflow-jobs/{b['jobs'][0]['job_id']}").json()["fields"] == second["fields"]
    )


def test_fields_survive_checkpoint_and_new_ownership(client, workflow):
    record, request = batch(client, workflow)
    key = record["jobs"][0]["job_id"]
    base = f"/workflow-jobs/{key}"
    worker = claim(client, key)
    saved = client.put(
        base + "/checkpoint", json={**owned(worker), "cursor": {"next_field": "optimizer"}}
    ).json()
    worker["revision"] = saved["revision"]
    failed = client.post(
        base + "/fail", json={**owned(worker), "error_message": "Synthetic interruption"}
    ).json()
    assert (
        client.post(base + "/retry", json={"expected_revision": failed["revision"]}).status_code
        == 200
    )
    fresh = claim(client, key)
    assert fresh["fields"] == request["fields"]
    assert fresh["cursor"] == {"next_field": "optimizer"}
    assert fresh["owner_token"] != worker["owner_token"]


@pytest.mark.parametrize("status", ["queued", "failed", "finished"])
def test_legacy_rows_remain_readable_without_guessed_configuration(client, workflow, db, status):
    collection_id = workflow["collection_id"]
    record = BatchRun(
        collection_id=UUID(collection_id),
        request_key=uuid4().hex,
        request_sha256="legacy",
        fields=None,
    )
    db.add(record)
    db.flush()
    job, _state = store.new_job(
        db,
        UUID(workflow["papers"][0]["paper_id"]),
        "extraction",
        uuid4().hex,
        "legacy",
        collection_id=collection_id,
        batch_id=record.batch_id,
    )
    job.status = status
    db.commit()
    key = str(job.job_id)
    response = client.get(url(workflow) + "/" + str(record.batch_id))
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["fields"] is None and saved["jobs"][0]["status"] == status
    assert client.get(f"/workflow-jobs/{key}").json()["fields"] is None
    assert client.post(f"/workflow-jobs/{key}/claim", json={}).status_code == 409
    if status == "failed":
        assert (
            client.post(f"/workflow-jobs/{key}/retry", json={"expected_revision": 0}).status_code
            == 409
        )
    assert client.get(f"/workflow-jobs/{key}").json()["status"] == status


@pytest.mark.parametrize("fields", [[], {}, "dataset", [None] * 201])
def test_database_rejects_invalid_definition_container(db, workflow, fields):
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(
            BatchRun(
                collection_id=workflow["collection_id"],
                request_key=uuid4().hex,
                request_sha256="test",
                fields=fields,
            )
        )
        db.flush()
    assert error.value.orig.sqlstate == "23514"
    assert error.value.orig.diag.constraint_name == "ck_batch_requested_fields"


@pytest.mark.parametrize("grouped", [False, True])
def test_plain_and_grouped_requested_roles_can_be_saved(client, workflow, grouped):
    record, _ = batch(client, workflow)
    job = next(
        item for item in record["jobs"] if item["paper_id"] == workflow["papers"][0]["paper_id"]
    )
    worker = claim(client, job["job_id"])
    body = extraction(workflow)
    if grouped:
        # Two requested roles across five experiments produce ten output values.
        body["fields"] = [
            {**deepcopy(field), "field_id": f"exp{n}.{field['field_id']}"}
            for n in range(1, 6)
            for field in body["fields"]
        ]
    response = client.post(
        f"/workflow-jobs/{job['job_id']}/complete-extraction",
        json={**owned(worker), "extraction": body},
    )
    assert response.status_code == 200, response.text
    result = client.get("/extractions/" + response.json()["result"]["extraction_id"]).json()
    assert {f["field_id"] for f in result["fields"]} == {f["field_id"] for f in body["fields"]}


@pytest.mark.parametrize("problem", ["unrequested", "missing", "zero_group", "leading_zero"])
def test_output_must_match_requested_roles_without_partial_commit(client, workflow, problem):
    record, _ = batch(client, workflow)
    job = next(
        item for item in record["jobs"] if item["paper_id"] == workflow["papers"][0]["paper_id"]
    )
    worker = claim(client, job["job_id"])
    body = extraction(workflow)
    if problem == "unrequested":
        body["fields"][0]["field_id"] = "exp1.model"
    if problem == "missing":
        body["fields"] = body["fields"][:1]
    if problem == "zero_group":
        body["fields"][0]["field_id"] = "exp0.dataset"
    if problem == "leading_zero":
        body["fields"][0]["field_id"] = "exp01.dataset"
    response = client.post(
        f"/workflow-jobs/{job['job_id']}/complete-extraction",
        json={**owned(worker), "extraction": body},
    )
    assert response.status_code == 422
    assert client.get(f"/collections/{workflow['collection_id']}/extractions").json() == []
    assert client.get(f"/workflow-jobs/{job['job_id']}").json()["revision"] == worker["revision"]
