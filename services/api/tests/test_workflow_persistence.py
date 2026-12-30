"""PostgreSQL acceptance for collections, reviewed extraction and fenced checkpoints."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.models import Paper, Passage
from app.services import workflow_store
from app.workflow_models import ExtractionEvidence, WorkflowJob
from sqlalchemy.exc import IntegrityError, OperationalError


@pytest.fixture(name="workflow")
def workflow_fixture(client, db):
    papers = []
    for number in (1, 2):
        paper = Paper(filename=f"workflow-{number}.pdf", page_count=1)
        db.add(paper)
        db.flush()
        passage = Passage(
            paper_id=paper.paper_id,
            passage_number=1,
            page_number=1,
            source_id=f"{paper.paper_id}:p1",
            text="The model uses Dataset Alpha and reports an accuracy of 90 percent.",
        )
        db.add(passage)
        db.flush()
        papers.append(
            {
                "paper_id": str(paper.paper_id),
                "passage_id": str(passage.passage_id),
                "source_id": passage.source_id,
                "text": passage.text,
            }
        )
    db.commit()
    collection = client.post("/collections", json={"name": "Study collection"}).json()
    collection_id = collection["collection_id"]
    assert (
        client.post(
            f"/collections/{collection_id}/papers",
            json={"paper_ids": [p["paper_id"] for p in papers]},
        ).status_code
        == 200
    )
    return {"collection_id": collection_id, "papers": papers}


def extraction(workflow, index=0):
    paper = workflow["papers"][index]
    return {
        "schema_version": "1.0",
        "paper_id": paper["paper_id"],
        "model": "synthetic-model",
        "prompt_version": "test-v1",
        "fields": [
            {
                "field_id": "dataset",
                "status": "reported",
                "value": "Dataset Alpha",
                "evidence": [
                    {
                        "paper_id": paper["paper_id"],
                        "passage_id": paper["passage_id"],
                        "page": 1,
                        "quote": "Dataset Alpha",
                    }
                ],
            },
            {
                "field_id": "optimizer",
                "status": "not_reported",
                "reason": "Not present in the source",
                "evidence": [],
            },
        ],
    }


def batch(client, workflow, *, key=None):
    payload = {
        "request_key": key or uuid4().hex,
        "fields": [
            {"field_id": "dataset", "description": "Dataset used for evaluation"},
            {"field_id": "optimizer", "description": "Optimizer used during training"},
        ],
        "paper_ids": [p["paper_id"] for p in workflow["papers"]],
    }
    response = client.post(f"/collections/{workflow['collection_id']}/batches", json=payload)
    assert response.status_code == 201, response.text
    return response.json(), payload


def claim(client, job_id):
    response = client.post(
        f"/workflow-jobs/{job_id}/claim", json={"worker_job_id": "synthetic-rq-id"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def owned(state):
    return {"owner_token": state["owner_token"], "expected_revision": state["revision"]}


def test_collection_crud_and_membership(client, workflow):
    key = workflow["collection_id"]
    url = f"/collections/{key}"
    assert client.get(url).json()["name"] == "Study collection"
    assert (
        client.put(url, json={"name": "Renamed", "description": "A description"}).status_code == 200
    )
    assert any(row["collection_id"] == key for row in client.get("/collections").json())
    assert client.get("/collections?limit=0").status_code == 422
    assert client.delete(url).status_code == 409
    paper_ids = [p["paper_id"] for p in workflow["papers"]]
    assert client.post(url + "/papers", json={"paper_ids": paper_ids}).json()[
        "paper_ids"
    ] == sorted(paper_ids)
    for paper_id in paper_ids:
        assert client.delete(url + "/papers/" + paper_id).status_code == 204
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_collection_with_results_is_deleted_only_on_request(client, workflow, db):
    url = f"/collections/{workflow['collection_id']}"
    paper_ids = [p["paper_id"] for p in workflow["papers"]]
    saved = client.post(url + "/extractions", json=extraction(workflow)).json()
    field = saved["fields"][0]
    evidence = extraction(workflow)["fields"][0]["evidence"]
    corrected = client.put(
        f"/extractions/{saved['extraction_id']}/fields/{field['field_record_id']}",
        json={
            "field_id": "dataset",
            "expected_version": field["version"],
            "status": "reported",
            "value": "Dataset Alpha",
            "evidence": evidence,
            "change_reason": "Checked",
            "actor": "tester",
            "review_state": "accepted",
        },
    )
    assert corrected.status_code == 200, corrected.text
    created, _ = batch(client, workflow)

    other = client.post("/collections", json={"name": "Other"}).json()["collection_id"]
    client.post(f"/collections/{other}/papers", json={"paper_ids": paper_ids})
    kept = client.post(f"/collections/{other}/extractions", json=extraction(workflow)).json()

    assert client.delete(url).status_code == 409  # never silently
    assert client.get(url).status_code == 200
    assert client.delete(url + "?include_results=true").status_code == 204

    assert client.get(url).status_code == 404
    assert client.get(f"/extractions/{saved['extraction_id']}").status_code == 404
    for job in created["jobs"]:
        # A message still waiting in RQ finds no job to start.
        assert client.post(f"/workflow-jobs/{job['job_id']}/claim", json={}).status_code == 404
    assert all(db.get(Paper, paper_id) is not None for paper_id in paper_ids)
    assert client.get(f"/extractions/{kept['extraction_id']}").json() == kept
    assert client.delete(url + "?include_results=true").status_code == 404


def test_collection_is_not_deleted_while_a_paper_is_being_read(client, workflow, db):
    url = f"/collections/{workflow['collection_id']}?include_results=true"
    created, _ = batch(client, workflow)
    job_id = created["jobs"][0]["job_id"]
    claim(client, job_id)
    assert client.delete(url).status_code == 409
    assert db.get(WorkflowJob, job_id) is not None

    # A crashed worker's expired lease must not block the user for ever.
    db.get(WorkflowJob, job_id).lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.delete(url).status_code == 204


def test_unknown_member_add_is_atomic(client, workflow):
    fresh = client.post("/collections", json={"name": "Empty"}).json()["collection_id"]
    response = client.post(
        f"/collections/{fresh}/papers",
        json={"paper_ids": [workflow["papers"][0]["paper_id"], str(uuid4())]},
    )
    assert response.status_code == 404
    assert client.get(f"/collections/{fresh}").json()["paper_ids"] == []


def test_extraction_save_replay_correction_and_history(client, workflow):
    url = f"/collections/{workflow['collection_id']}/extractions"
    payload = extraction(workflow)
    response = client.post(url, json=payload)
    assert response.status_code == 201, response.text
    row = response.json()
    extraction_id = row["extraction_id"]
    assert client.post(url, json=payload).json()["extraction_id"] == extraction_id
    assert len(client.get(url).json()) == 1
    field = next(item for item in row["fields"] if item["field_id"] == "dataset")
    detail = f"/extractions/{extraction_id}/fields/{field['field_record_id']}"
    correction = {
        **payload["fields"][0],
        "value": "Dataset Alpha (reviewed)",
        "expected_version": 1,
        "change_reason": "Clarify the label",
        "actor": "Salma",
    }
    corrected = client.put(detail, json=correction)
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["version"] == 2
    history = client.get(detail + "/history").json()
    assert len(history) == 1
    assert history[0]["before"]["value"] == "Dataset Alpha"
    assert history[0]["after"]["value"] == "Dataset Alpha (reviewed)"
    assert history[0]["actor"] == "Salma"
    assert client.put(detail, json=correction).status_code == 409
    # Worker replay returns the reviewed state instead of destroying corrections.
    replay = client.post(url, json=payload).json()
    saved = next(item for item in replay["fields"] if item["field_id"] == "dataset")
    assert saved["value"] == "Dataset Alpha (reviewed)"
    assert saved["original"]["value"] == "Dataset Alpha"
    assert replay["revision"] == 2
    changed = deepcopy(payload)
    changed["fields"][0]["value"] = "Changed model output"
    assert client.post(url, json=changed).status_code == 409
    assert (
        client.delete(
            f"/collections/{workflow['collection_id']}/papers/{payload['paper_id']}"
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "problem",
    [
        "foreign_paper",
        "foreign_passage",
        "wrong_page",
        "fake_quote",
        "no_evidence",
        "bad_status",
        "duplicate_field",
        "unreported_value",
        "missing_reason",
    ],
)
def test_invalid_extraction_is_not_saved(client, workflow, problem):
    payload = extraction(workflow)
    ev = payload["fields"][0]["evidence"][0]
    if problem == "foreign_paper":
        ev["paper_id"] = workflow["papers"][1]["paper_id"]
    if problem == "foreign_passage":
        ev["passage_id"] = workflow["papers"][1]["passage_id"]
    if problem == "wrong_page":
        ev["page"] = 2
    if problem == "fake_quote":
        ev["quote"] = "Invented evidence"
    if problem == "no_evidence":
        payload["fields"][0]["evidence"] = []
    if problem == "bad_status":
        payload["fields"][0]["status"] = "done"
    if problem == "duplicate_field":
        payload["fields"].append(payload["fields"][0])
    if problem == "unreported_value":
        payload["fields"][1]["value"] = "invented"
    if problem == "missing_reason":
        payload["fields"][1].pop("reason")
    url = f"/collections/{workflow['collection_id']}/extractions"
    assert client.post(url, json=payload).status_code == 422
    assert client.get(url).json() == []


def test_unrelated_field_history_is_hidden(client, workflow):
    url = f"/collections/{workflow['collection_id']}/extractions"
    first = client.post(url, json=extraction(workflow)).json()
    second = client.post(url, json=extraction(workflow, 1)).json()
    wrong = f"/extractions/{first['extraction_id']}/fields/{second['fields'][0]['field_record_id']}"
    assert client.get(wrong + "/history").status_code == 404


def test_batch_idempotency_and_aggregate_counts(client, workflow):
    record, payload = batch(client, workflow)
    url = f"/collections/{workflow['collection_id']}/batches"
    replay = client.post(url, json=payload).json()
    assert replay["batch_id"] == record["batch_id"]
    assert replay["total"] == 2 and replay["counts"]["queued"] == 2
    changed = {**payload, "paper_ids": [payload["paper_ids"][0]]}
    assert client.post(url, json=changed).status_code == 409
    other = client.post("/collections", json={"name": "Another"}).json()["collection_id"]
    assert client.get(f"/collections/{other}/batches/{record['batch_id']}").status_code == 404


def test_checkpoint_failure_retry_and_atomic_completion(client, workflow):
    record, _ = batch(client, workflow)
    job = next(
        row for row in record["jobs"] if row["paper_id"] == workflow["papers"][0]["paper_id"]
    )
    key = job["job_id"]
    url = f"/workflow-jobs/{key}"
    state = claim(client, key)
    checkpoint = client.put(
        url + "/checkpoint", json={**owned(state), "cursor": {"completed_fields": ["dataset"]}}
    )
    assert checkpoint.status_code == 200
    assert checkpoint.json()["worker_job_id"] == "synthetic-rq-id"
    assert "owner_token" not in client.get(url).json()
    assert client.put(url + "/checkpoint", json={**owned(state), "cursor": {}}).status_code == 409
    state["revision"] = checkpoint.json()["revision"]
    failed = client.post(
        url + "/fail", json={**owned(state), "error_message": "Synthetic interruption"}
    ).json()
    assert failed["status"] == "failed"
    assert failed["cursor"] == {"completed_fields": ["dataset"]}
    assert (
        client.post(url + "/retry", json={"expected_revision": failed["revision"]}).status_code
        == 200
    )
    resumed = claim(client, key)
    assert resumed["owner_token"] != state["owner_token"]
    assert resumed["cursor"] == failed["cursor"] and resumed["attempts"] == 2
    completion = {**owned(resumed), "extraction": extraction(workflow)}
    finished = client.post(url + "/complete-extraction", json=completion)
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "finished"
    assert client.post(url + "/complete-extraction", json=completion).json() == finished.json()
    assert client.post(url + "/claim", json={}).status_code == 409
    progress = client.get(
        f"/collections/{workflow['collection_id']}/batches/{record['batch_id']}"
    ).json()
    assert progress["counts"] == {"queued": 1, "started": 0, "finished": 1, "failed": 0}


def test_expired_lease_reclaim_fences_old_worker(client, workflow, db):
    record, _ = batch(client, workflow)
    key = record["jobs"][0]["job_id"]
    old = claim(client, key)
    assert client.post(f"/workflow-jobs/{key}/claim", json={}).status_code == 409
    state = db.get(WorkflowJob, key)
    state.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    fresh = claim(client, key)
    assert fresh["attempts"] == 2 and fresh["owner_token"] != old["owner_token"]
    assert (
        client.put(
            f"/workflow-jobs/{key}/checkpoint", json={**owned(old), "cursor": {"stale": True}}
        ).status_code
        == 409
    )


def test_result_and_finished_state_roll_back_together(client, workflow, monkeypatch):
    record, _ = batch(client, workflow)
    job = next(
        row for row in record["jobs"] if row["paper_id"] == workflow["papers"][0]["paper_id"]
    )
    key = job["job_id"]
    state = claim(client, key)

    def outage(*args, **kwargs):
        raise OperationalError("UPDATE", {}, RuntimeError("synthetic outage"))

    with monkeypatch.context() as context:
        context.setattr(workflow_store, "finish", outage)
        response = client.post(
            f"/workflow-jobs/{key}/complete-extraction",
            json={**owned(state), "extraction": extraction(workflow)},
        )
    assert response.status_code == 503
    assert client.get(f"/collections/{workflow['collection_id']}/extractions").json() == []
    current = client.get(f"/workflow-jobs/{key}").json()
    assert current["status"] == "started" and current["revision"] == state["revision"]


@pytest.mark.parametrize(
    "problem", ["wrong_token", "stale_revision", "huge_cursor", "non_integer_revision"]
)
def test_bad_checkpoint_is_rejected(client, workflow, problem):
    record, _ = batch(client, workflow)
    key = record["jobs"][0]["job_id"]
    state = claim(client, key)
    payload = {**owned(state), "cursor": {"next": 1}}
    expected = 409
    if problem == "wrong_token":
        payload["owner_token"] = str(uuid4())
    if problem == "stale_revision":
        payload["expected_revision"] = 0
    if problem == "huge_cursor":
        payload["cursor"] = {"data": "x" * 33000}
        expected = 422
    if problem == "non_integer_revision":
        payload["expected_revision"] = True
        expected = 422
    assert client.put(f"/workflow-jobs/{key}/checkpoint", json=payload).status_code == expected
    assert client.get(f"/workflow-jobs/{key}").json()["cursor"] == {}


def test_database_rejects_cross_paper_evidence(client, workflow, db):
    saved = client.post(
        f"/collections/{workflow['collection_id']}/extractions", json=extraction(workflow)
    ).json()
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(
            ExtractionEvidence(
                field_record_id=saved["fields"][0]["field_record_id"],
                paper_id=workflow["papers"][0]["paper_id"],
                passage_id=workflow["papers"][1]["passage_id"],
                page=1,
                quote="Quote",
            )
        )
        db.flush()
    assert error.value.orig.sqlstate == "23503"


def test_correction_failure_leaves_value_and_history_unchanged(client, workflow, monkeypatch):
    payload = extraction(workflow)
    saved = client.post(
        f"/collections/{workflow['collection_id']}/extractions", json=payload
    ).json()
    field = next(f for f in saved["fields"] if f["field_id"] == "dataset")
    detail = f"/extractions/{saved['extraction_id']}/fields/{field['field_record_id']}"

    def outage(*args, **kwargs):
        raise OperationalError("INSERT", {}, RuntimeError("synthetic outage"))

    with monkeypatch.context() as context:
        context.setattr(workflow_store, "save_evidence", outage)
        response = client.put(
            detail,
            json={
                **payload["fields"][0],
                "value": "Reviewed",
                "expected_version": 1,
                "change_reason": "Review",
            },
        )
    assert response.status_code == 503
    assert client.get(detail + "/history").json() == []
    reloaded = client.get(f"/extractions/{saved['extraction_id']}").json()
    assert reloaded == saved


def test_concurrent_workers_cannot_both_claim_one_job():
    """Independent real connections race over a committed job, not a shared fixture session."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.database import SessionLocal
    from app.models import Job
    from app.workflow_models import BatchRun, Collection, CollectionPaper
    from app.workflow_schemas import BatchWrite, ClaimWrite
    from fastapi import HTTPException
    from sqlalchemy import delete, select

    with SessionLocal() as session:
        paper = Paper(filename="claim-race.pdf", page_count=1)
        session.add(paper)
        session.flush()
        collection = Collection(name="Claim contention")
        session.add(collection)
        session.flush()
        session.add(
            CollectionPaper(collection_id=collection.collection_id, paper_id=paper.paper_id)
        )
        session.flush()
        batch_record = workflow_store.create_batch(
            session,
            collection.collection_id,
            BatchWrite(
                paper_ids=[paper.paper_id],
                request_key=uuid4().hex,
                fields=[{"field_id": "dataset", "description": "Dataset used"}],
            ),
        )
        state = session.scalar(
            select(WorkflowJob).where(WorkflowJob.batch_id == batch_record.batch_id)
        )
        job_id, paper_id = state.job_id, paper.paper_id
        batch_id, collection_id = batch_record.batch_id, collection.collection_id
        session.commit()
    barrier = Barrier(2)

    def contender():
        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                workflow_store.claim(session, job_id, ClaimWrite())
                session.commit()
                return 200
            except HTTPException as error:
                session.rollback()
                return error.status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: contender(), range(2)))
        assert sorted(results) == [200, 409]
    finally:
        with SessionLocal() as session:
            session.execute(delete(WorkflowJob).where(WorkflowJob.job_id == job_id))
            session.execute(delete(Job).where(Job.job_id == job_id))
            session.execute(delete(BatchRun).where(BatchRun.batch_id == batch_id))
            session.execute(
                delete(CollectionPaper).where(CollectionPaper.collection_id == collection_id)
            )
            session.execute(delete(Collection).where(Collection.collection_id == collection_id))
            session.execute(delete(Paper).where(Paper.paper_id == paper_id))
            session.commit()


def test_different_field_corrections_preserve_aggregate_revision_with_stale_session():
    """An older session must not lose the other reviewer's revision increment."""
    from app.database import SessionLocal
    from app.workflow_models import (
        Collection,
        CollectionPaper,
        CorrectionHistory,
        ExtractionField,
        ExtractionRecord,
    )
    from app.workflow_schemas import CorrectionWrite, ExtractionWrite
    from sqlalchemy import delete, select

    with SessionLocal() as session:
        paper = Paper(filename="correction-race.pdf", page_count=1)
        collection = Collection(name="Correction revision test")
        session.add_all([paper, collection])
        session.flush()
        session.add(
            CollectionPaper(collection_id=collection.collection_id, paper_id=paper.paper_id)
        )
        session.flush()
        record = workflow_store.save_extraction(
            session,
            collection.collection_id,
            ExtractionWrite(
                paper_id=paper.paper_id,
                fields=[
                    {"field_id": name, "status": "not_reported", "reason": "Not stated"}
                    for name in ("dataset", "optimizer")
                ],
            ),
        )
        session.flush()
        fields = session.scalars(
            select(ExtractionField)
            .where(ExtractionField.extraction_id == record.extraction_id)
            .order_by(ExtractionField.field_id)
        ).all()
        extraction_id, collection_id, paper_id = (
            record.extraction_id,
            collection.collection_id,
            paper.paper_id,
        )
        field_ids = [row.field_record_id for row in fields]
        session.commit()
    try:
        with SessionLocal() as stale:
            cached = stale.get(ExtractionRecord, extraction_id)
            assert cached.revision == 1
            for index, name in enumerate(("dataset", "optimizer")):
                payload = CorrectionWrite(
                    field_id=name,
                    status="not_reported",
                    reason="Reviewed absence",
                    expected_version=1,
                    review_state="accepted",
                    change_reason="Review completed",
                )
                if index == 0:
                    with SessionLocal() as reviewer:
                        workflow_store.correct_field(
                            reviewer, extraction_id, field_ids[index], payload
                        )
                        reviewer.commit()
                else:
                    workflow_store.correct_field(stale, extraction_id, field_ids[index], payload)
                    stale.commit()
            assert cached.revision == 3
        with SessionLocal() as check:
            assert check.get(ExtractionRecord, extraction_id).revision == 3
    finally:
        with SessionLocal() as session:
            session.execute(
                delete(CorrectionHistory).where(CorrectionHistory.field_record_id.in_(field_ids))
            )
            session.execute(
                delete(ExtractionField).where(ExtractionField.extraction_id == extraction_id)
            )
            session.execute(
                delete(ExtractionRecord).where(ExtractionRecord.extraction_id == extraction_id)
            )
            session.execute(
                delete(CollectionPaper).where(CollectionPaper.collection_id == collection_id)
            )
            session.execute(delete(Collection).where(Collection.collection_id == collection_id))
            session.execute(delete(Paper).where(Paper.paper_id == paper_id))
            session.commit()
