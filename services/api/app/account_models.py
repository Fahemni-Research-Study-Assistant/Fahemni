"""Accounts, and what an account keeps for each paper: the PDF and its chat."""

from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class User(Base):
    __tablename__ = "users"

    user_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email = Column(Text, nullable=False, unique=True)  # always lower case
    name = Column(Text, nullable=False)
    password_hash = Column(Text, nullable=False)
    failed_logins = Column(Integer, nullable=False, server_default="0")
    locked_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    # Only the hash is kept, so a copy of the database cannot be used to sign in.
    token_sha256 = Column(Text, primary_key=True)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)


class PaperFile(Base):
    """The uploaded PDF, apart from `papers` so that lists never read it."""

    __tablename__ = "paper_files"

    paper_id = Column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), primary_key=True
    )
    data = Column(LargeBinary, nullable=False)


class PaperChat(Base):
    __tablename__ = "paper_chats"

    paper_id = Column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), primary_key=True
    )
    messages = Column(JSONB, nullable=False)
