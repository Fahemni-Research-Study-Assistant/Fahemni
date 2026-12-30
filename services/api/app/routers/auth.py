"""Create an account, sign in, sign out."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.orm import Session

from app import accounts
from app.routers.study import study_db

router = APIRouter(prefix="/auth", tags=["Accounts"])
DB = Annotated[Session, Depends(study_db)]


def _email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Enter a valid email address.")
    return value


Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Email
    password: SecretStr = Field(min_length=1, max_length=200)


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Email
    name: Annotated[str, Field(max_length=80), AfterValidator(str.strip), Field(min_length=1)]
    password: SecretStr = Field(min_length=8, max_length=200)


class Account(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    email: str
    name: str


def _start(db: Session, response: Response, user) -> Account:
    token = accounts.new_session(db, user)
    account = Account.model_validate(user)
    db.commit()
    accounts.set_cookie(response, token)
    return account


@router.post("/register", status_code=201)
def register(payload: Register, response: Response, db: DB) -> Account:
    user = accounts.register(db, payload.email, payload.name, payload.password.get_secret_value())
    return _start(db, response, user)


@router.post("/login")
def login(payload: SignIn, response: Response, db: DB) -> Account:
    return _start(db, response, accounts.sign_in(db, payload.email, payload.password.get_secret_value()))


@router.post("/logout", status_code=204)
def logout(request: Request, db: DB) -> Response:
    accounts.end_session(db, request.cookies.get(accounts.COOKIE))
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(accounts.COOKIE, path="/")
    return response


@router.get("/me")
def me(user: accounts.CurrentUser, response: Response) -> Account:
    response.headers["Cache-Control"] = "no-store"
    return Account.model_validate(user)
