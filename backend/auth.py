"""
Authentication module: self-declared role-based accounts.

Design notes (see AGENTS.md / project_status_checklist.md, Stage 2):
- Role is self-declared at signup, NOT identity-verified. This is
  role-based PERSONALIZATION enforced at the API layer, not a security
  boundary against someone falsely claiming a professional identity.
  Say this explicitly in the paper if this feature is described there.
- Backed by a dedicated SQLite file (backend/data/users.db, or USERS_DB if set), kept fully
  separate from mapping.db (which is a generated artifact, rebuilt from
  ipc_bns_mapping.csv on every startup if the CSV is newer). users.db
  must NEVER be dropped/regenerated — it holds real user data. Only
  CREATE TABLE IF NOT EXISTS is used here, never a rebuild-from-source
  step like mapping.db has.
- No refresh-token flow, no email verification, no password reset —
  deliberately out of scope for this project. Token expiry is long
  (24h) to avoid needing a refresh flow at all.
"""

import os
import re
import sqlite3
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import bcrypt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError

import ratelimit

load_dotenv()

# --- Config ------------------------------------------------------------------

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
if not JWT_SECRET_KEY:
    raise RuntimeError(
        "JWT_SECRET_KEY not set. Add a long random string to backend/.env, e.g.\n"
        '  JWT_SECRET_KEY=<output of `python -c "import secrets; print(secrets.token_hex(32))"`>'
    )

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hours

VALID_ROLES = ("lawyer", "judge", "student", "public")

DEFAULT_DB_PATH = Path(__file__).parent / "data" / "users.db"


def users_db_path(environ=None) -> Path:
    """USERS_DB (a file path) if set and not blank, else backend/data/users.db. The one place the
    users DB location is decided; everything opens it through DB_PATH."""
    value = (os.environ if environ is None else environ).get("USERS_DB", "").strip()
    return Path(value).expanduser() if value else DEFAULT_DB_PATH


DB_PATH = users_db_path()

# tokenUrl is just for OpenAPI docs' "Authorize" button - doesn't affect behavior
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

router = APIRouter(prefix="/auth", tags=["auth"])


# --- DB setup ------------------------------------------------------------------

def init_users_db() -> None:
    """Create the users table if it doesn't exist. Call this once at server
    startup (see main.py integration notes). Safe to call every startup —
    CREATE TABLE IF NOT EXISTS never touches existing rows."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('lawyer','judge','student','public')),
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# --- Schemas ------------------------------------------------------------------

# --- Sign-up rules for NEW accounts (fix/security, audit S5) ---------------------------------------
# Existing accounts keep working: login trims the input and finds old names (any case, spaces,
# 8-character passwords) as before; these rules apply only when an account is created.
USERNAME_PATTERN = re.compile(r"^[a-z0-9._-]{3,50}$")
NEW_PASSWORD_MIN = 10
PASSWORD_MAX = 128
COMMON_PASSWORDS_FILE = Path(__file__).resolve().parent / "reference" / "common_passwords.txt"


@lru_cache(maxsize=1)
def _common_passwords() -> frozenset[str]:
    """SecLists' 10,000 most common passwords (reference/common_passwords.README.md), lower-cased."""
    try:
        lines = COMMON_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return frozenset()
    return frozenset(line.strip().lower() for line in lines if line.strip())


def new_username(raw: str) -> str:
    """The stored form of a new username: trimmed and lower-cased."""
    return raw.strip().lower()


class SignupRequest(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=PASSWORD_MAX)
    role: str

    @field_validator("username")
    @classmethod
    def _username_rules(cls, value: str) -> str:
        name = new_username(value)
        if not name:
            raise PydanticCustomError("username", "Enter a username.")
        if not 3 <= len(name) <= 50:
            raise PydanticCustomError("username", "Use 3 to 50 characters.")
        if not USERNAME_PATTERN.match(name):
            raise PydanticCustomError(
                "username", "Use only letters, numbers, dots, underscores and hyphens (no spaces).")
        return name

    @model_validator(mode="after")
    def _password_rules(self) -> "SignupRequest":
        password = self.password
        if len(password) < NEW_PASSWORD_MIN:
            raise _password_error(f"Use at least {NEW_PASSWORD_MIN} characters.")
        lowered = password.strip().lower()
        if lowered in _common_passwords():
            raise _password_error("This password is too common. Choose a less guessable one.")
        if self.username and self.username in lowered:
            raise _password_error("The password must not contain the username.")
        return self


def _password_error(message: str) -> ValidationError:
    return ValidationError.from_exception_data(
        "SignupRequest",
        [{"type": PydanticCustomError("password", message), "loc": ("password",), "input": "***"}],
    )


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class RoleChangeRequest(BaseModel):
    role: str


class CurrentUser(BaseModel):
    user_id: int
    username: str
    role: str


# --- Internal helpers ------------------------------------------------------------------

def hash_password(password: str) -> str:
    """bcrypt has a hard 72-byte input limit; truncate defensively (signup
    already caps password length at 128 chars via the schema, but this
    guards against any bytes-vs-chars edge case with non-ASCII input)."""
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))


def _create_access_token(data: dict, expires_delta: timedelta) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def _find_login_account(conn: sqlite3.Connection, typed: str):
    """The account a login means (S5), so no existing account is locked out: the name exactly as
    typed (old accounts may contain spaces or capitals), then trimmed, then trimmed and ignoring case
    when exactly one account matches that way."""
    columns = "SELECT id, username, password_hash, role FROM users"
    row = conn.execute(f"{columns} WHERE username = ?", (typed,)).fetchone()
    trimmed = typed.strip()
    if row is None and trimmed:
        row = conn.execute(f"{columns} WHERE username = ?", (trimmed,)).fetchone()
    if row is None and trimmed:
        rows = conn.execute(f"{columns} WHERE lower(trim(username)) = ?", (trimmed.lower(),)).fetchall()
        row = rows[0] if len(rows) == 1 else None
    return row


# --- Routes ------------------------------------------------------------------

@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(req: SignupRequest):
    if req.role not in VALID_ROLES:
        raise HTTPException(400, f"role must be one of {VALID_ROLES}")

    conn = _get_conn()
    try:
        # S5: a new name may not differ from an existing one only in case or spaces.
        existing = conn.execute(
            "SELECT id FROM users WHERE lower(trim(username)) = ?", (req.username,)
        ).fetchone()
        if existing:
            raise HTTPException(400, "Username already taken")

        password_hash = hash_password(req.password)
        cursor = conn.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (req.username, password_hash, req.role, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        user_id = cursor.lastrowid
    finally:
        conn.close()

    token = _create_access_token(
        {"sub": req.username, "user_id": user_id, "role": req.role},
        timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(access_token=token, username=req.username, role=req.role)


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, request: Request):
    # S4: attempts per IP per minute, and recent failures per username, before the password check.
    ratelimit.check_login_allowed(ratelimit.client_ip(request), req.username.strip())
    conn = _get_conn()
    try:
        row = _find_login_account(conn, req.username)
    finally:
        conn.close()

    if not row or not verify_password(req.password, row["password_hash"]):
        ratelimit.record_login_failure(req.username.strip())
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect username or password")
    ratelimit.record_login_success(req.username.strip())

    token = _create_access_token(
        {"sub": row["username"], "user_id": row["id"], "role": row["role"]},
        timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(access_token=token, username=row["username"], role=row["role"])


# --- Dependencies for role-gating other routers ------------------------------

def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> CurrentUser:
    credentials_exception = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
        user_id = payload.get("user_id")
        role = payload.get("role")
        if username is None or role is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    return CurrentUser(user_id=user_id, username=username, role=role)


def require_role(*allowed_roles: str):
    """Dependency factory for gating other routers by role, e.g.:

        from auth import require_role
        @router.post("/upload")
        def upload(..., user = Depends(require_role("lawyer", "judge"))):
            ...

    Do NOT wire this into existing routes (documents.py, qa.py, search.py)
    yet - get signup/login verified standalone first, per the project's
    usual verify-before-proceeding convention.
    """
    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"This feature requires role: {', '.join(allowed_roles)}",
            )
        return user
    return _check


# --- Change role (defined after get_current_user, which it depends on) ------------

@router.patch("/role", response_model=TokenResponse)
def change_role(req: RoleChangeRequest, user: CurrentUser = Depends(get_current_user)):
    """Change the signed-in user's own role (fix/legal-trust, audit U1) and return a fresh token for it.

    Like sign-up, the new role is self-declared and NOT verified: anyone can switch to "judge". Roles
    stay personalisation enforced at the API layer, not a security boundary (see module docstring).
    """
    if req.role not in VALID_ROLES:
        raise HTTPException(400, f"role must be one of {VALID_ROLES}")
    conn = _get_conn()
    try:
        cursor = conn.execute("UPDATE users SET role = ? WHERE id = ? AND username = ?",
                              (req.role, user.user_id, user.username))
        conn.commit()
        updated = cursor.rowcount
    finally:
        conn.close()
    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    token = _create_access_token(
        {"sub": user.username, "user_id": user.user_id, "role": req.role},
        timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(access_token=token, username=user.username, role=req.role)
