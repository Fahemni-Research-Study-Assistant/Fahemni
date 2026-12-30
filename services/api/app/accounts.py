"""Passwords, sessions, and the check that people only reach their own records.

`require_access` runs before every route that is not public (see main.py). It looks at the IDs in
the address, so a new route under /papers/{paper_id} or /collections/{collection_id} is private
without extra code. A record of somebody else answers 404, exactly like one that does not exist.
"""

import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.account_models import User, UserSession
from app.audio_models import AudioRecord
from app.database import get_db
from app.models import Job, Paper
from app.services.import_progress import import_owner
from app.workflow_models import Collection, ExtractionRecord

COOKIE = "fahemni_session"
SESSION_DAYS = 30
MAX_FAILED_LOGINS = 10
LOCK_MINUTES = 15
_SCRYPT = {"n": 2**15, "r": 8, "p": 3}
_SCRYPT_MEMORY = 64 * 1024 * 1024


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_SCRYPT_MEMORY)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = _SCRYPT.values()
    return f"scrypt${n}${r}${p}${salt.hex()}${_scrypt(password, salt, n, r, p).hex()}"


def check_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, expected = stored.split("$")
    actual = _scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, bytes.fromhex(expected))


# Checked for an unknown email, so that the answer takes as long as for a known one.
_NOBODY = hash_password(secrets.token_hex())


def register(db: Session, email: str, name: str, password: str) -> User:
    hashed = hash_password(password)
    # One at a time: exactly one account can be the first.
    db.execute(select(func.pg_advisory_xact_lock(4_817_001)))
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    first = db.scalar(select(User.user_id).limit(1)) is None
    user = User(email=email, name=name, password_hash=hashed)
    db.add(user)
    db.flush()
    if first:
        # Papers and collections from before accounts existed belong to whoever used the app.
        for model in (Paper, Collection):
            db.execute(update(model).where(model.owner_id.is_(None)).values(owner_id=user.user_id))
    return user


def sign_in(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email).with_for_update())
    now = datetime.now(UTC)
    if user is not None and user.locked_until is not None and user.locked_until > now:
        raise HTTPException(429, f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes.")
    if not check_password(password, user.password_hash if user else _NOBODY) or user is None:
        if user is not None:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.failed_logins = 0
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            db.commit()
        raise HTTPException(401, "The email or the password is wrong.")
    user.failed_logins = 0
    user.locked_until = None
    return user


def set_password(db: Session, user: User, password: str) -> None:
    """A new password also signs the account out everywhere."""
    user.password_hash = hash_password(password)
    user.failed_logins = 0
    user.locked_until = None
    db.execute(delete(UserSession).where(UserSession.user_id == user.user_id))


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db: Session, user: User) -> str:
    now = datetime.now(UTC)
    db.execute(
        delete(UserSession).where(UserSession.user_id == user.user_id, UserSession.expires_at <= now)
    )
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_sha256=_digest(token), user_id=user.user_id,
                       expires_at=now + timedelta(days=SESSION_DAYS)))
    return token


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(UserSession).where(UserSession.token_sha256 == _digest(token)))


def set_cookie(response, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", path="/",
        # Set COOKIE_SECURE=true once the app is served over HTTPS.
        secure=os.getenv("COOKIE_SECURE", "").strip().lower() == "true",
    )


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    token = request.cookies.get(COOKIE)
    try:
        user = token and db.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.user_id)
            .where(UserSession.token_sha256 == _digest(token), UserSession.expires_at > func.now())
        )
        db.commit()  # some routes wait minutes for the model; do not hold a connection meanwhile
    except SQLAlchemyError as exc:
        raise HTTPException(503, "The database could not be read.") from exc
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]

# The owner of the record that an ID in the address points to.
_OWNERS = {
    "paper_id": lambda key: select(Paper.owner_id).where(Paper.paper_id == key),
    "collection_id": lambda key: select(Collection.owner_id).where(Collection.collection_id == key),
    "audio_id": lambda key: select(Paper.owner_id).join(
        AudioRecord, AudioRecord.paper_id == Paper.paper_id).where(AudioRecord.audio_id == key),
    "extraction_id": lambda key: select(Collection.owner_id).join(
        ExtractionRecord, ExtractionRecord.collection_id == Collection.collection_id
    ).where(ExtractionRecord.extraction_id == key),
    "job_id": lambda key: select(Paper.owner_id).join(
        Job, Job.paper_id == Paper.paper_id).where(Job.job_id == key),
}


def require_access(
    request: Request, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
) -> None:
    for name, value in request.path_params.items():
        if name == "import_id":
            try:
                owner = import_owner(value)
            except RedisError as exc:
                raise HTTPException(503, "Import service unavailable") from exc
            if owner != (str(user.user_id) if user.user_id else None):
                raise HTTPException(404, "Import session not found")
        elif name in _OWNERS:
            try:
                key = UUID(value)
            except ValueError:
                continue  # the route itself answers 422
            try:
                row = db.execute(_OWNERS[name](key)).first()
                db.commit()
            except SQLAlchemyError as exc:
                raise HTTPException(503, "The database could not be read.") from exc
            if row is None or row[0] != user.user_id:
                raise HTTPException(404, "Paper not found." if name == "paper_id" else "Record not found.")


def require_own_papers(db: Session, user: User, paper_ids) -> None:
    """For paper IDs in a request body, which `require_access` does not see."""
    wanted = set(paper_ids)
    found = set(db.scalars(
        select(Paper.paper_id).where(Paper.paper_id.in_(wanted), Paper.owner_id == user.user_id)
    ))
    if found != wanted:
        raise HTTPException(404, "Record not found.")


def skip_accounts(app) -> None:
    """For scripts and tests that call the app inside their own process, without signing in.

    They work on records without an owner, which no account can see.
    """
    app.dependency_overrides[current_user] = lambda: User(user_id=None)
    app.dependency_overrides[require_access] = lambda: None
