from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import auth, config
from ..db import sqlite

router = APIRouter(prefix="/api/auth", tags=["auth"], dependencies=[Depends(auth.csrf_guard)])


class Credentials(BaseModel):
    name: str | None = None
    email: str
    password: str


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(config.SESSION_COOKIE, token, httponly=True, samesite="lax", secure=config.COOKIE_SECURE,
                    max_age=config.SESSION_DAYS * 86400, path="/")


@router.post("/register")
def register(body: Credentials, response: Response):
    email = body.email.strip().lower()
    err = auth.validate_credentials(body.name, email, body.password, True)
    if err:
        raise HTTPException(400, err)
    try:
        with sqlite.connect() as con:
            cur = con.execute("INSERT INTO users(name, email, password_hash) VALUES (?,?,?)", (body.name.strip(), email, auth.hash_password(body.password)))
            uid = cur.lastrowid
    except Exception as e:  # unique violation
        if "UNIQUE" in str(e).upper():
            raise HTTPException(409, "An account with this email already exists.")
        raise
    _set_cookie(response, auth.create_session(uid))
    return {"id": uid, "name": body.name.strip(), "email": email}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    email = body.email.strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    if auth.throttled(key):
        raise HTTPException(429, "Too many failed attempts. Please wait a few minutes and try again.")
    err = auth.validate_credentials(None, email, body.password, False)
    with sqlite.connect() as con:
        r = con.execute("SELECT id, name, email, password_hash FROM users WHERE email=?", (email,)).fetchone()
    ok = (not err) and r is not None and auth.verify_password(body.password, r["password_hash"])
    if not ok:
        auth.record_failure(key)
        raise HTTPException(401, "Incorrect email or password.")
    auth.clear_failures(key)
    _set_cookie(response, auth.create_session(r["id"]))
    return {"id": r["id"], "name": r["name"], "email": r["email"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    auth.destroy_session(request.cookies.get(config.SESSION_COOKIE))
    response.delete_cookie(config.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(auth.current_user)):
    return {"user": user}
