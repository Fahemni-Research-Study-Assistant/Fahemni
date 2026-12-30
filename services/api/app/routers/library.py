"""What a person finds again later: the list of their papers, each PDF and each chat."""

import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.account_models import PaperChat, PaperFile
from app.accounts import CurrentUser
from app.models import Paper
from app.routers.study import StudyDB
from app.services.paper_delete import delete_paper
from app.workflow_models import Collection, CollectionPaper

router = APIRouter(prefix="/papers", tags=["My papers"])
MAX_CHAT_BYTES = 5 * 1024 * 1024


@router.get("")
def list_papers(
    db: StudyDB,
    user: CurrentUser,
    search: Annotated[str, Query(max_length=200)] = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """The papers of this account, newest first."""
    wanted = [Paper.owner_id == user.user_id]
    if search.strip():
        wanted.append(or_(*(column.icontains(search.strip(), autoescape=True)
                            for column in (Paper.title, Paper.filename))))
    rows = db.execute(
        select(Paper, PaperFile.paper_id.is_not(None))
        .outerjoin(PaperFile, PaperFile.paper_id == Paper.paper_id)
        .where(*wanted)
        .order_by(Paper.created_at.desc(), Paper.paper_id)
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "total": db.scalar(select(func.count()).select_from(Paper).where(*wanted)),
        "papers": [
            {
                "paper_id": paper.paper_id,
                "filename": paper.filename,
                "title": paper.title,
                "page_count": paper.page_count,
                "created_at": paper.created_at,
                "has_file": has_file,
            }
            for paper, has_file in rows
        ],
    }


@router.get("/{paper_id}/collections")
def paper_collections(paper_id: UUID, db: StudyDB) -> list[str]:
    """The names of the comparisons that contain this paper, to warn before deleting it."""
    return list(db.scalars(
        select(Collection.name)
        .join(CollectionPaper, CollectionPaper.collection_id == Collection.collection_id)
        .where(CollectionPaper.paper_id == paper_id)
        .order_by(Collection.name)))


@router.delete("/{paper_id}", status_code=204)
def remove_paper(paper_id: UUID, db: StudyDB) -> Response:
    delete_paper(db, paper_id)
    db.commit()
    return Response(status_code=204)


@router.get("/{paper_id}/file")
def read_file(paper_id: UUID, db: StudyDB):
    data = db.scalar(select(PaperFile.data).where(PaperFile.paper_id == paper_id))
    if data is None:
        raise HTTPException(404, "The PDF of this paper was not saved.")
    return Response(data, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


class SavedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=0)
    question: str = Field(min_length=1, max_length=2000)
    answer: dict  # as the chat shows it; the browser checks it again when it is read


class SavedChat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[SavedMessage] = Field(max_length=50)


@router.get("/{paper_id}/saved-chat")
def read_chat(paper_id: UUID, db: StudyDB) -> SavedChat:
    return SavedChat(messages=db.scalar(
        select(PaperChat.messages).where(PaperChat.paper_id == paper_id)) or [])


@router.put("/{paper_id}/saved-chat", status_code=204)
def save_chat(paper_id: UUID, payload: SavedChat, db: StudyDB) -> Response:
    messages = payload.model_dump()["messages"]
    text = json.dumps(messages)
    if len(text) > MAX_CHAT_BYTES:
        raise HTTPException(413, "This chat is too long to save.")
    if "\\u0000" in text:
        raise HTTPException(422, "The chat contains a character that cannot be saved.")
    statement = insert(PaperChat).values(paper_id=paper_id, messages=messages)
    db.execute(statement.on_conflict_do_update(
        index_elements=["paper_id"], set_={"messages": statement.excluded.messages}))
    db.commit()
    return Response(status_code=204)
