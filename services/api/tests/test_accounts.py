"""Accounts: signing in, and that nobody reaches the records of somebody else."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app import accounts
from app.account_models import PaperFile, User, UserSession
from app.database import Base
from app.main import app
from app.models import Paper
from app.routers import imports
from app.workflow_models import Collection, WorkflowJob
from fastapi.routing import APIRoute
from sqlalchemy import delete, func, select, update

pytestmark = pytest.mark.accounts
PDF = (Path(__file__).parent / "fixtures" / "sample_multi_page.pdf").read_bytes()
PASSWORD = "correct horse"
PUBLIC = {"/health", "/ready", "/metrics", "/auth/register", "/auth/login", "/auth/logout"}


@pytest.fixture(autouse=True)
def cheap_passwords(monkeypatch):
    monkeypatch.setattr(accounts, "_SCRYPT", {"n": 2, "r": 8, "p": 1})


def join(client, name):
    """A new account; returns its cookie, so that one client can act for several people."""
    client.cookies.clear()
    response = client.post("/auth/register", json={
        "email": f"{name}@Example.com", "name": name, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.cookies[accounts.COOKIE]


def act_as(client, token):
    client.cookies.clear()
    client.cookies.set(accounts.COOKIE, token)


def upload(client):
    response = client.post("/papers", files={"file": ("study.pdf", PDF, "application/pdf")})
    assert response.status_code == 200, response.text
    return response.json()


def test_an_account_signs_in_and_out(client, db):
    response = client.post("/auth/register", json={
        "email": " Student@Example.com ", "name": " Rama ", "password": PASSWORD})
    assert response.json() == {"email": "student@example.com", "name": "Rama"}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" not in cookie
    assert client.get("/auth/me").json()["name"] == "Rama"
    user = db.scalar(select(User).where(User.email == "student@example.com"))
    assert PASSWORD not in user.password_hash
    token = client.cookies[accounts.COOKIE]
    assert db.get(UserSession, token) is None  # the database holds only a hash of it

    assert client.post("/auth/logout").status_code == 204
    act_as(client, token)  # a copy of the old cookie is useless
    assert client.get("/auth/me").status_code == 401
    client.cookies.clear()
    credentials = {"email": "STUDENT@example.com", "password": PASSWORD}
    assert client.post("/auth/login", json=credentials).status_code == 200
    assert client.get("/auth/me").status_code == 200


def test_cookie_is_secure_when_the_app_is_served_over_https(client, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "true")
    response = client.post("/auth/register", json={"email": "a@b.co", "name": "A", "password": PASSWORD})
    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.parametrize("change", [
    {"email": "no-at-sign"}, {"password": "short"}, {"name": "   "}, {"owner_id": str(uuid4())}])
def test_bad_registrations_are_refused(client, change):
    body = {"email": "a@b.co", "name": "A", "password": PASSWORD, **change}
    assert client.post("/auth/register", json=body).status_code == 422


def test_email_is_used_once_and_sign_in_does_not_tell_which_part_is_wrong(client):
    join(client, "a")
    again = {"email": "A@example.com", "name": "B", "password": PASSWORD}
    assert client.post("/auth/register", json=again).status_code == 409
    wrong = client.post("/auth/login", json={"email": "a@example.com", "password": "wrong"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())
    assert wrong.status_code == 401


def test_guessing_passwords_is_stopped_for_a_while(client, db):
    join(client, "a")
    guess = {"email": "a@example.com", "password": "wrong"}
    for _ in range(accounts.MAX_FAILED_LOGINS):
        assert client.post("/auth/login", json=guess).status_code == 401
    right = {**guess, "password": PASSWORD}
    assert client.post("/auth/login", json=right).status_code == 429
    db.execute(update(User).values(locked_until=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.post("/auth/login", json=right).status_code == 200


def test_an_expired_session_and_a_new_password_both_sign_out(client, db):
    act_as(client, join(client, "a"))
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.get("/papers").status_code == 401
    act_as(client, join(client, "b"))
    assert client.get("/papers").status_code == 200
    accounts.set_password(db, db.scalar(select(User).where(User.email == "b@example.com")), "a new one")
    assert client.get("/papers").status_code == 401
    assert client.post("/auth/login", json={
        "email": "b@example.com", "password": "a new one"}).status_code == 200


def routes():
    def walk(items):
        for route in items:
            if isinstance(route, APIRoute):
                yield route
            elif hasattr(route, "original_router"):  # newer FastAPI keeps included routers whole
                yield from walk(route.original_router.routes)
    return list(walk(app.routes))


def test_every_route_needs_an_account(client):
    checked = 0
    for route in routes():
        if route.path in PUBLIC:
            continue
        path = route.path
        for name in route.param_convertors:
            path = path.replace(f"{{{name}}}", str(uuid4())).replace(f"{{{name}:path}}", "x")
        for method in route.methods:
            response = client.request(method, path)
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked > 60


def test_papers_are_private_and_the_same_pdf_can_belong_to_two_people(client, db):
    a, b = join(client, "a"), join(client, "b")
    act_as(client, a)
    mine = upload(client)
    assert mine["status"] == "stored" and upload(client)["status"] == "duplicate"
    paper = mine["paper_id"]
    note = client.post(f"/papers/{paper}/notes", json={"text": "secret", "page_number": 1})
    assert note.status_code == 201, note.text
    collection = client.post("/collections", json={"name": "Mine"}).json()
    assert "owner_id" not in collection
    cid = collection["collection_id"]
    assert client.post(f"/collections/{cid}/papers", json={"paper_ids": [paper]}).status_code == 200

    act_as(client, b)
    assert client.get("/papers").json() == {"total": 0, "papers": []}
    assert client.get("/collections").json() == []
    for path in (f"/papers/{paper}", f"/papers/{paper}/file", f"/papers/{paper}/notes",
                 f"/papers/{paper}/saved-chat", f"/papers/{paper}/audio-records",
                 f"/papers/{paper}/saved-concept-graph", f"/collections/{cid}",
                 f"/collections/{cid}/extractions"):
        assert client.get(path).status_code == 404, path
    assert client.delete(f"/collections/{cid}").status_code == 404
    own = client.post("/collections", json={"name": "Theirs"}).json()["collection_id"]
    stolen = client.post(f"/collections/{own}/papers", json={"paper_ids": [paper]})
    assert stolen.status_code == 404
    theirs = upload(client)  # the same PDF is a new paper for them, without the notes
    assert theirs["status"] == "stored" and theirs["paper_id"] != paper
    assert client.get(f"/papers/{theirs['paper_id']}/notes").json() == []

    act_as(client, a)
    assert client.get("/papers").json()["total"] == 1
    assert client.get(f"/papers/{paper}/notes").json()[0]["text"] == "secret"


def test_jobs_audio_and_extractions_of_others_are_hidden(client):
    a, b = join(client, "a"), join(client, "b")
    act_as(client, a)
    paper = upload(client)["paper_id"]
    page = client.get(f"/papers/{paper}").json()["passages"][0]
    audio = client.post(f"/papers/{paper}/audio-records", json={
        "request_key": str(uuid4()), "kind": "read_aloud", "source_kind": "selection",
        "text": page["text"], "sources": [{
            "page_number": 1, "source_id": page["source_id"],
            "start_offset": 0, "end_offset": len(page["text"])}]}).json()
    cid = client.post("/collections", json={"name": "Mine"}).json()["collection_id"]
    client.post(f"/collections/{cid}/papers", json={"paper_ids": [paper]})
    batch = client.post(f"/collections/{cid}/batches", json={
        "request_key": str(uuid4()), "paper_ids": [paper],
        "fields": [{"field_id": "task", "description": "The task"}]}).json()
    paths = [f"/audio-records/{audio['audio_id']}", f"/audio-records/{audio['audio_id']}/progress",
             f"/workflow-jobs/{audio['job']['job_id']}", f"/collections/{cid}/batches/{batch['batch_id']}",
             f"/collections/{cid}/batches/{batch['batch_id']}/progress"]
    assert [client.get(path).status_code for path in paths] == [200] * len(paths)
    act_as(client, b)
    assert [client.get(path).status_code for path in paths] == [404] * len(paths)


def test_imports_belong_to_who_started_them(client, monkeypatch):
    a, b = join(client, "a"), join(client, "b")
    owners = {}
    monkeypatch.setattr(imports, "create_import",
                        lambda total, owner: owners.setdefault("one", str(owner)) and "one")
    monkeypatch.setattr(imports, "get_import_progress", lambda key: {"import_id": key})
    monkeypatch.setattr(accounts, "import_owner", owners.get)
    act_as(client, a)
    assert client.post("/papers/imports", json={"total": 1}).status_code == 201
    assert client.get("/papers/imports/one").status_code == 200
    act_as(client, b)
    assert client.get("/papers/imports/one").status_code == 404
    assert client.get("/papers/imports/unknown").status_code == 404


def test_the_first_account_keeps_what_was_there_before_accounts(client, db):
    # Undone after the test, like everything it does.
    for model in (Paper, Collection):
        db.execute(update(model).values(owner_id=None))
    db.execute(delete(User))
    old = Paper(filename="old.pdf", page_count=1)
    db.add_all([old, Collection(name="Old")])
    db.flush()
    a, b = join(client, "a"), join(client, "b")
    act_as(client, a)
    assert str(old.paper_id) in {p["paper_id"] for p in client.get("/papers").json()["papers"]}
    assert "Old" in {c["name"] for c in client.get("/collections").json()}
    act_as(client, b)
    assert client.get("/papers").json()["total"] == 0


def test_my_papers_can_be_searched_and_opened_again(client, db):
    act_as(client, join(client, "a"))
    paper = upload(client)["paper_id"]
    listed = client.get("/papers", params={"search": "STUDY"}).json()
    assert listed["total"] == 1 and listed["papers"][0]["has_file"] is True
    assert client.get("/papers", params={"search": "%"}).json()["total"] == 0
    response = client.get(f"/papers/{paper}/file")
    assert response.content == PDF and response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "private, no-store"

    # A paper from before PDFs were kept: uploading it again adds the PDF, not a second paper.
    db.execute(delete(PaperFile))
    assert client.get("/papers").json()["papers"][0]["has_file"] is False
    assert client.get(f"/papers/{paper}/file").status_code == 404
    assert upload(client) == {"paper_id": paper, "status": "duplicate", "page_count": 3}
    assert client.get(f"/papers/{paper}/file").content == PDF


def test_the_chat_of_a_paper_is_saved(client):
    act_as(client, join(client, "a"))
    path = f"/papers/{upload(client)['paper_id']}/saved-chat"
    assert client.get(path).json() == {"messages": []}
    message = {"id": 0, "question": "Why?", "answer": {"kind": "paper", "text": "Because."}}
    assert client.put(path, json={"messages": [message]}).status_code == 204
    assert client.get(path).json() == {"messages": [message]}
    assert client.put(path, json={"messages": []}).status_code == 204
    assert client.get(path).json() == {"messages": []}
    assert client.put(path, json={"messages": [message] * 51}).status_code == 422
    big = {**message, "answer": {"text": "x" * (5 * 1024 * 1024)}}
    assert client.put(path, json={"messages": [big]}).status_code == 413
    assert client.put(path, json={"messages": [{**message, "question": "\0"}]}).status_code == 422


def test_passwords_of_any_length_are_checked_exactly():
    stored = accounts.hash_password("كلمة سر طويلة")
    assert accounts.check_password("كلمة سر طويلة", stored)
    assert not accounts.check_password("كلمة سر", stored)
    assert accounts.hash_password("same") != accounts.hash_password("same")


def test_a_body_with_an_unknown_paper_is_refused(client, db):
    act_as(client, join(client, "a"))
    user = SimpleNamespace(user_id=db.scalar(select(User.user_id).where(User.email == "a@example.com")))
    with pytest.raises(accounts.HTTPException):
        accounts.require_own_papers(db, user, [uuid4()])


def paper_with_everything(client):
    """A paper with a note, term, concept, chat, recording and comparison result."""
    paper = upload(client)["paper_id"]
    page = client.get(f"/papers/{paper}").json()["passages"][0]
    quote = page["text"].strip()[:40].strip()
    evidence = {"paper_id": paper, "passage_id": page["passage_id"], "page": 1, "quote": quote}

    def post(path, body):
        response = client.post(path, json=body)
        assert response.status_code in (200, 201), (path, response.text)
        return response.json()

    post(f"/papers/{paper}/notes", {"text": "note", "page_number": 1})
    post(f"/papers/{paper}/jargon", {"term": "t", "definition": "d", "explanation_origin": "paper",
        "passage_id": page["passage_id"], "page_number": 1, "quote": quote})
    post(f"/papers/{paper}/concepts", {
        "concept_id": "c", "label": "C", "explanation": "e", "explanation_origin": "paper",
        "relevance": "r", "evidence": [evidence]})
    client.put(f"/papers/{paper}/saved-chat", json={"messages": [{"id": 0, "question": "q", "answer": {}}]})
    post(f"/papers/{paper}/audio-records", {
        "request_key": str(uuid4()), "kind": "read_aloud", "source_kind": "selection", "text": page["text"],
        "sources": [{"page_number": 1, "source_id": page["source_id"],
                     "start_offset": 0, "end_offset": len(page["text"])}]})
    cid = post("/collections", {"name": "Compared"})["collection_id"]
    post(f"/collections/{cid}/papers", {"paper_ids": [paper]})
    batch = post(f"/collections/{cid}/batches", {
        "request_key": str(uuid4()), "paper_ids": [paper],
        "fields": [{"field_id": "task", "description": "The task"}]})
    result = post(f"/collections/{cid}/extractions", {
        "paper_id": paper, "schema_version": "1.0", "fields": [{
            "field_id": "task", "status": "reported", "value": "v",
            "evidence": [evidence]}]})
    field = result["fields"][0]
    corrected = client.put(f"/extractions/{result['extraction_id']}/fields/{field['field_record_id']}", json={
        "field_id": "task", "expected_version": 1, "status": "reported", "value": "better", "evidence": field["evidence"],
        "actor": "me", "change_reason": "test"})
    assert corrected.status_code == 200, corrected.text
    return paper, cid, batch


def test_deleting_a_paper_removes_everything_made_from_it_and_nothing_else(client, db):
    a, b = join(client, "a"), join(client, "b")
    act_as(client, b)
    kept = upload(client)["paper_id"]
    act_as(client, a)
    paper, cid, batch = paper_with_everything(client)
    tables = [table for table in Base.metadata.sorted_tables if "paper_id" in table.columns]

    def rows():
        return {table.name: db.scalar(select(func.count()).select_from(table).where(
            table.c.paper_id == paper)) for table in tables}
    # A graph needs a whole concept map; every other table must be part of this test.
    assert {name for name, count in rows().items() if not count} <= {"concept_graph_states"}
    assert client.get(f"/papers/{paper}/collections").json() == ["Compared"]

    act_as(client, b)
    assert client.delete(f"/papers/{paper}").status_code == 404
    act_as(client, a)
    assert client.delete(f"/papers/{paper}").status_code == 204
    assert set(rows().values()) == {0}
    assert client.get("/papers").json()["total"] == 0
    assert client.get(f"/collections/{cid}").json()["paper_ids"] == []
    assert client.get(f"/collections/{cid}/batches/{batch['batch_id']}").status_code == 404
    assert client.delete(f"/papers/{paper}").status_code == 404
    assert upload(client)["status"] == "stored"  # it can be added again, as a new paper
    act_as(client, b)
    assert client.get(f"/papers/{kept}/file").content == PDF


def test_a_paper_is_not_deleted_while_it_is_being_read(client, db):
    act_as(client, join(client, "a"))
    paper, _, batch = paper_with_everything(client)
    job = batch["jobs"][0]["job_id"]
    assert client.post(f"/workflow-jobs/{job}/claim", json={}).status_code == 200
    assert client.delete(f"/papers/{paper}").status_code == 409
    assert client.get("/papers").json()["total"] == 1
    # A crashed worker must not block it for ever.
    db.execute(update(WorkflowJob).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
               .where(WorkflowJob.job_id == job))
    assert client.delete(f"/papers/{paper}").status_code == 204
