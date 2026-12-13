import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from os import environ
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, SecretStr

COOKIE_NAME = "session"
SESSION_SECONDS = 8 * 60 * 60
PASSWORD_ITERATIONS = 600_000
SECURE_COOKIE = environ.get("AUTH_COOKIE_SECURE", "false").lower() == "true"
router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


class Credentials(BaseModel):
    username: str
    password: SecretStr


def valid_username(username):
    return re.fullmatch(r"[A-Za-z0-9_]{3,32}", username) is not None


def valid_password(password):
    return 15 <= len(password) <= 128


def password_digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)


def session_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthStore:
    def __init__(self, path):
        self.database = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock, self.database:
            self.database.execute("PRAGMA foreign_keys = ON")
            self.database.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL, password_hash BLOB NOT NULL)")
            self.database.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at INTEGER NOT NULL)")

    def create_user(self, username, password):
        salt = secrets.token_bytes(16)
        digest = password_digest(password, salt)
        with self.lock, self.database:
            cursor = self.database.execute("INSERT INTO users (username, salt, password_hash) VALUES (?, ?, ?) ON CONFLICT(username) DO NOTHING", (username.lower(), salt, digest))
            return cursor.rowcount == 1

    def authenticate(self, username, password):
        with self.lock:
            user = self.database.execute("SELECT id, username, salt, password_hash FROM users WHERE username = ?", (username.lower(),)).fetchone()
        salt = user[2] if user else bytes(16)
        expected = user[3] if user else bytes(32)
        matches = hmac.compare_digest(password_digest(password, salt), expected)  # Perform hashing even if the username does not exist.
        if user is None or not matches:
            return None
        return user[0], user[1]

    def create_session(self, user_id, previous_token=None):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.lock, self.database:
            self.database.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            if previous_token:
                self.database.execute("DELETE FROM sessions WHERE token_hash = ?", (session_digest(previous_token),))
            self.database.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)", (session_digest(token), user_id, now + SESSION_SECONDS))
        return token

    def get_username(self, token):
        if not token:
            return None
        with self.lock:
            user = self.database.execute("SELECT users.username FROM sessions JOIN users ON sessions.user_id = users.id WHERE sessions.token_hash = ? AND sessions.expires_at > ?", (session_digest(token), int(time.time()))).fetchone()
        return user[0] if user else None

    def delete_session(self, token):
        if token:
            with self.lock, self.database:
                self.database.execute("DELETE FROM sessions WHERE token_hash = ?", (session_digest(token),))

    def close(self):
        with self.lock:
            self.database.close()


def get_auth_store(request: Request):
    return request.app.state.auth_store


def current_user(request: Request):
    return get_auth_store(request).get_username(request.cookies.get(COOKIE_NAME))


def require_user(request: Request):
    username = current_user(request)
    if username is None:
        raise HTTPException(status_code=401, detail="Login required.")
    return username


def require_same_origin(request: Request):
    origin = request.headers.get("origin")
    if origin is not None and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(status_code=403, detail="Cross-origin request rejected.")
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        raise HTTPException(status_code=403, detail="Cross-origin request rejected.")


def auth_page(request, mode):
    if current_user(request) is not None:
        return RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
    return templates.TemplateResponse(request, "auth.html", {"mode": mode}, headers={"Cache-Control": "no-store"})


@router.get("/signup")
def signup_page(request: Request):
    return auth_page(request, "signup")


@router.get("/login")
def login_page(request: Request):
    return auth_page(request, "login")


@router.post("/signup", status_code=201, dependencies=[Depends(require_same_origin)])
def signup(body: Credentials, request: Request):
    password = body.password.get_secret_value()
    if not 3 <= len(body.username) <= 32:
        raise HTTPException(status_code=400, detail="Username must contain 3-32 characters.")
    if not valid_username(body.username):
        raise HTTPException(status_code=400, detail="Username may only contain letters, digits and _.")
    if not valid_password(password):
        raise HTTPException(status_code=400, detail="Password must contain 15-128 characters.")
    if not get_auth_store(request).create_user(body.username, password):
        raise HTTPException(status_code=409, detail="Username already exists.")
    return {"username": body.username.lower()}


@router.post("/login", dependencies=[Depends(require_same_origin)])
def login(body: Credentials, request: Request, response: Response):
    password = body.password.get_secret_value()
    if not valid_username(body.username) or not valid_password(password):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    auth_store = get_auth_store(request)
    user = auth_store.authenticate(body.username, password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = auth_store.create_session(user[0], request.cookies.get(COOKIE_NAME))
    response.set_cookie(key=COOKIE_NAME, value=token, max_age=SESSION_SECONDS, httponly=True, secure=SECURE_COOKIE, samesite="lax", path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"username": user[1]}


@router.post("/logout", status_code=204, dependencies=[Depends(require_same_origin)])
def logout(request: Request):
    get_auth_store(request).delete_session(request.cookies.get(COOKIE_NAME))
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(key=COOKIE_NAME, path="/", httponly=True, secure=SECURE_COOKIE, samesite="lax")
    return response
