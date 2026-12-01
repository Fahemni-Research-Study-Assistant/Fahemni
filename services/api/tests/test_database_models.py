"""PostgreSQL round trips and constraints for the Week 1 jobs/notes tables.

The shared db fixture rolls these tests back. Restart durability is checked
separately through the real API with scripts/check_database_persistence.py.
"""

import pytest
from app.models import Job, Note, Paper, Passage
from sqlalchemy.exc import IntegrityError


@pytest.fixture
def paper(db):
    paper = Paper(filename="database-test.pdf", page_count=1)
    db.add(paper)
    db.flush()
    return paper


@pytest.fixture
def passage(db, paper):
    passage = Passage(
        paper_id=paper.paper_id,
        passage_number=1,
        page_number=1,
        source_id=f"{paper.paper_id}:p1",
        text="Synthetic source passage for the database tests.",
    )
    db.add(passage)
    db.flush()
    return passage


@pytest.mark.parametrize("status", [None, "started", "finished", "failed"])
def test_job_can_be_saved_and_reloaded(db, paper, status):
    values = {
        "paper_id": paper.paper_id,
        "worker_job_id": "synthetic-worker-job",
        "job_type": "extraction",
    }
    if status is not None:
        values["status"] = status

    job = Job(**values)
    db.add(job)
    db.commit()
    job_id = job.job_id
    paper_id = paper.paper_id

    # Force a SELECT instead of accepting the original in-memory ORM object.
    db.expunge_all()
    saved = db.get(Job, job_id)

    assert saved is not None
    assert saved.paper_id == paper_id
    assert saved.worker_job_id == "synthetic-worker-job"
    assert saved.job_type == "extraction"
    assert saved.status == (status or "queued")
    assert saved.created_at is not None


@pytest.mark.parametrize("status", ["running", "done", "cancelled", ""])
def test_invalid_job_status_is_rejected(db, paper, status):
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(Job(paper_id=paper.paper_id, job_type="extraction", status=status))
        db.flush()

    assert error.value.orig.sqlstate == "23514"  # PostgreSQL check_violation
    assert error.value.orig.diag.constraint_name == "ck_jobs_status_valid"


def test_note_can_be_saved_and_reloaded(db, paper, passage):
    note = Note(
        paper_id=paper.paper_id,
        passage_id=passage.passage_id,
        page_number=1,
        text="My synthetic study note.",
    )
    db.add(note)
    db.commit()
    note_id = note.note_id
    paper_id = paper.paper_id
    passage_id = passage.passage_id

    db.expunge_all()
    saved = db.get(Note, note_id)

    assert saved is not None
    assert saved.paper_id == paper_id
    assert saved.passage_id == passage_id
    assert saved.page_number == 1
    assert saved.text == "My synthetic study note."
    assert saved.created_at is not None
    assert saved.updated_at is not None


def test_paper_level_note_does_not_require_a_passage(db, paper):
    note = Note(paper_id=paper.paper_id, text="A note about the whole paper.")
    db.add(note)
    db.commit()
    note_id = note.note_id
    paper_id = paper.paper_id

    db.expunge_all()
    saved = db.get(Note, note_id)

    assert saved is not None
    assert saved.paper_id == paper_id
    assert saved.passage_id is None
    assert saved.text == "A note about the whole paper."


def test_note_cannot_reference_another_papers_passage(db, paper, passage):
    other_paper = Paper(filename="other-database-test.pdf", page_count=1)
    db.add(other_paper)
    db.flush()

    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(
            Note(
                paper_id=other_paper.paper_id,
                passage_id=passage.passage_id,
                page_number=1,
                text="This note must not point to another paper's passage.",
            )
        )
        db.flush()

    assert error.value.orig.sqlstate == "23503"  # PostgreSQL foreign_key_violation
    assert error.value.orig.diag.constraint_name == "fk_notes_passage_same_paper"
