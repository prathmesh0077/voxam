import hmac
import re
import threading
import time
from dataclasses import dataclass

import bcrypt
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .api import ApiError, JsonBody, bad, conflict, empty, field, hash_text, java_length, java_strip, missing, token, user
from .database import execute, row, rows, scalar

router = APIRouter(prefix="/api")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
COOKIE = "JSESSIONID"
USER_COLUMNS = "id,email,name,role,avatar_id,photo_key as photo_version"


class User(BaseModel):
    id: int
    email: str
    name: str
    role: str
    avatar_id: str | None = Field(serialization_alias="avatarId")
    photo_version: str | None = Field(serialization_alias="photoVersion")


@dataclass
class Session:
    csrf: str
    touched: float
    account: int | None = None
    auth_version: int | None = None


class Sessions:
    def __init__(self, secure):
        self.secure = secure
        self.sessions = {}
        self.last_sign_in = {}
        self.lock = threading.Lock()
        self.dummy = password_hash(token(16))

    def load(self, request):
        identifier = request.cookies.get(COOKIE)
        request.state.session_id = identifier
        request.state.new_cookie = None
        now = time.monotonic()
        with self.lock:
            for key in list(self.sessions):
                if now - self.sessions[key].touched >= 3600:
                    self.sessions.pop(key)
            session = self.sessions.get(identifier)
            if session is not None:
                session.touched = now
        request.state.session = session
        return session

    def rotate(self, request, account=None, auth_version=None):
        identifier = token(16).upper()
        session = Session(token(24), time.monotonic(), account, auth_version)
        with self.lock:
            self.sessions.pop(request.state.session_id, None)
            self.sessions[identifier] = session
        request.state.session_id = identifier
        request.state.session = session
        request.state.new_cookie = identifier
        return session

    def invalidate(self, request):
        with self.lock:
            self.sessions.pop(request.state.session_id, None)
        request.state.session = None
        request.state.new_cookie = None

    def check_login_rate(self, email):
        now = time.monotonic()
        with self.lock:
            for key in list(self.last_sign_in):
                if now - self.last_sign_in[key] > 10:
                    self.last_sign_in.pop(key)
            previous = self.last_sign_in.get(email)
            self.last_sign_in[email] = now
        if previous is not None and now - previous < 1:
            raise ApiError(429, "Try again in a moment.")

    def cookie(self, request, response):
        if request.state.new_cookie is not None:
            response.set_cookie(COOKIE, request.state.new_cookie, httponly=True,
                                samesite="strict", secure=self.secure)


def authenticate(request):
    request.state.account = None
    session = request.app.state.sessions.load(request)
    if session is not None and session.account is not None:
        with request.app.state.db.begin() as db:
            account = row(db, f"""
                select {USER_COLUMNS} from account
                where id=? and auth_version=? and active and password_hash is not null
            """, session.account, session.auth_version)
        if account is not None:
            request.state.account = User.model_validate(account)
    if request.method not in SAFE_METHODS:
        supplied = request.headers.get("X-CSRF-Token")
        if session is None or supplied is None or not hmac.compare_digest(session.csrf.encode(), supplied.encode()):
            raise ApiError(403, "Reload to refresh your session.")


def password_hash(value):
    return bcrypt.hashpw(value.encode(), bcrypt.gensalt(rounds=12)).decode()


def normalize_email(value):
    normalized = java_strip(value).lower()
    if java_length(normalized) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized, re.ASCII):
        raise bad("Enter a valid email.")
    return normalized


def password(body):
    value = body.get("password")
    if not isinstance(value, str) or not value or len(value.encode()) > 72:
        raise bad("Enter a password of up to 72 bytes.")
    return value


def validate_password(value):
    if java_length(value) < 12 or len(value.encode()) > 72:
        raise bad("Use at least 12 characters and at most 72 bytes for your password.")


def bootstrap(database, settings):
    with database.begin() as db:
        if java_strip(settings.admin_email) and scalar(db, "select count(*) from account") == 0:
            validate_password(settings.admin_password)
            execute(db, "insert into account(email,name,role,password_hash) values (?, 'College admin', 'ADMIN', ?)",
                    normalize_email(settings.admin_email), password_hash(settings.admin_password))


@router.get("/session")
def get_session(request: Request):
    sessions = request.app.state.sessions
    session = request.state.session or sessions.rotate(request)
    account = request.state.account
    return {"csrf": session.csrf, "user": account.model_dump(by_alias=True) if account else None}


@router.post("/auth/login")
def login(request: Request, body: JsonBody):
    email = normalize_email(field(body, "email", 254))
    sessions = request.app.state.sessions
    sessions.check_login_rate(email)
    with request.app.state.db.begin() as db:
        account = row(db, "select id,password_hash,auth_version from account where email=? and active and password_hash is not null", email)
    supplied = password(body)
    encoded = account["password_hash"] if account else sessions.dummy
    try:
        matches = bcrypt.checkpw(supplied.encode(), encoded.encode())
    except ValueError:
        matches = False
    if not matches or account is None:
        raise ApiError(401, "Check your email and password.")
    sessions.rotate(request, account["id"], account["auth_version"])
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request):
    request.app.state.sessions.invalidate(request)
    return empty()


@router.post("/auth/activate")
def activate(request: Request, body: JsonBody):
    supplied = password(body)
    validate_password(supplied)
    with request.app.state.db.begin() as db:
        updated = execute(db, """
            update account set password_hash=?, activation_hash=null, activation_until=null
            where email=? and active and activation_hash=? and activation_until>now()
        """, password_hash(supplied), normalize_email(field(body, "email", 254)),
            hash_text(field(body, "code", 100).lower())).rowcount
        if updated != 1:
            raise bad("The activation code is invalid or expired.")
    return empty()


@router.get("/admin/accounts")
def accounts(request: Request):
    user(request, "ADMIN")
    with request.app.state.db.begin() as db:
        return rows(db, f"select {USER_COLUMNS},active,password_hash is not null as activated from account order by name")


@router.post("/admin/accounts")
def approve(request: Request, body: JsonBody):
    user(request, "ADMIN")
    role = field(body, "role", 10)
    if role not in {"STUDENT", "TEACHER"}:
        raise bad("Choose a teacher or student account.")
    code = token(12)
    with request.app.state.db.begin() as db:
        if execute(db, """
            insert into account(email,name,role,activation_hash,activation_until)
            values (?,?,?,?,now()+interval '24 hours') on conflict(email) do nothing
        """, normalize_email(field(body, "email", 254)), field(body, "name", 120), role, hash_text(code)).rowcount == 0:
            raise conflict("This email already has an account.")
    return {"code": code}


@router.post("/admin/accounts/{id}/reset")
def reset(id: int, request: Request):
    user(request, "ADMIN")
    code = token(12)
    with request.app.state.db.begin() as db:
        if execute(db, """
            update account set password_hash=null,auth_version=auth_version+1,activation_hash=?,activation_until=now()+interval '24 hours'
            where id=? and role <> 'ADMIN' and active
        """, hash_text(code), id).rowcount == 0:
            raise missing()
    return {"code": code}


@router.patch("/admin/accounts/{id}")
def change_status(id: int, request: Request, body: JsonBody):
    user(request, "ADMIN")
    active = body.get("active")
    if type(active) is not bool:
        raise bad("Provide an account status.")
    with request.app.state.db.begin() as db:
        if execute(db, """
            update account set active=?,auth_version=auth_version+1,activation_hash=null,activation_until=null
            where id=? and role<>'ADMIN'
        """, active, id).rowcount == 0:
            raise missing()
    return empty()
