from datetime import datetime
from secrets import compare_digest
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import Connection, RowMapping, text
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth.passwords import (
    PASSWORD_MAX,
    PASSWORD_MIN,
    USERNAME_MAX,
    dummy_hash,
    hasher,
    normalize_username,
    password_matches,
)
from app.auth.store import (
    SESSION_SECONDS,
    TOKEN_LENGTH,
    create_session,
    find_session,
    record,
    reserve_attempt,
    token_digest,
    update_password,
)
from app.config import Settings

PREFIX = "/api/v1/auth"
COOKIE_PATH = "/api/v1"
BODY_MAX = 4096
INVENTORY_BODY_MAX = 32768
UPLOAD_PATH = "/api/v1/imports"
INVENTORY_PATHS = (
    "/api/v1/assets",
    "/api/v1/categories",
    "/api/v1/asset-models",
    "/api/v1/vendors",
    "/api/v1/procurements",
    "/api/v1/activity",
    "/api/v1/credentials",
    "/api/v1/people",
    "/api/v1/allocations",
    "/api/v1/licenses",
    UPLOAD_PATH,
)
router = APIRouter(prefix=PREFIX, tags=["authentication"])


def is_inventory_path(path: str) -> bool:
    return any(path == base or path.startswith(base + "/") for base in INVENTORY_PATHS)


class AuthBoundary:
    def __init__(self, app: ASGIApp, origin: str) -> None:
        self.app = app
        self.origin = origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inventory = is_inventory_path(scope["path"])
        if not inventory and not scope["path"].startswith(PREFIX + "/"):
            await self.app(scope, receive, send)
            return

        async def send_private(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        if scope["method"] in {"POST", "PATCH"}:
            if scope["path"] == UPLOAD_PATH:
                await self.app(scope, receive, send_private)
                return
            limit = INVENTORY_BODY_MAX if inventory else BODY_MAX
            if scope["path"].startswith(UPLOAD_PATH + "/"):
                limit = 256 * 1024
            if scope["path"].startswith("/api/v1/credentials"):
                limit = 112 * 1024
            headers = Headers(scope=scope)
            if not inventory and headers.getlist("origin") != [self.origin]:
                await JSONResponse({"detail": "Invalid request origin."}, 403)(
                    scope, receive, send_private
                )
                return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > limit:
                    await JSONResponse({"detail": "Request body too large."}, 413)(
                        scope, receive, send_private
                    )
                    return
                body.extend(chunk)
                if not message.get("more_body"):
                    break

            if (
                body
                and headers.get("content-type", "").partition(";")[0].strip().lower()
                != "application/json"
            ):
                await JSONResponse({"detail": "Expected application/json."}, 415)(
                    scope, receive, send_private
                )
                return

            original_receive = receive
            delivered = False

            async def receive_body() -> Message:
                nonlocal delivered
                if delivered:
                    return await original_receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body)}

            receive = receive_body

        await self.app(scope, receive, send_private)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    username: str = Field(min_length=1, max_length=USERNAME_MAX)
    password: SecretStr = Field(min_length=1, max_length=PASSWORD_MAX)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    current_password: SecretStr = Field(min_length=1, max_length=PASSWORD_MAX)
    new_password: SecretStr = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)


class SessionInfo(BaseModel):
    username: str
    csrf_token: str
    expires_at: datetime


class AuthEvent(BaseModel):
    event_type: str
    occurred_at: datetime
    outcome: str


def cookie_name(settings: Settings) -> str:
    return (
        "__Secure-nexus_session"
        if urlsplit(settings.origin).scheme == "https"
        else "nexus_session"
    )


def write_cookie(request: Request, response: Response, token: str | None) -> None:
    name = cookie_name(request.app.state.settings)
    if token is None:
        response.delete_cookie(
            name,
            path=COOKIE_PATH,
            secure=name.startswith("__Secure-"),
            httponly=True,
            samesite="strict",
        )
    else:
        response.set_cookie(
            name,
            token,
            max_age=SESSION_SECONDS,
            path=COOKIE_PATH,
            secure=name.startswith("__Secure-"),
            httponly=True,
            samesite="strict",
        )


def require_session(
    connection: Connection, request: Request, *, csrf: bool = False
) -> RowMapping:
    session = find_session(
        connection, request.cookies.get(cookie_name(request.app.state.settings))
    )
    if session is None:
        raise HTTPException(401, "Sign in required.")
    if csrf:
        tokens = request.headers.getlist("x-csrf-token")
        if (
            len(tokens) != 1
            or len(tokens[0]) != TOKEN_LENGTH
            or not tokens[0].isascii()
            or not compare_digest(tokens[0], session["csrf_token"])
        ):
            raise HTTPException(403, "Invalid request token.")
    return session


def lock_user(connection: Connection, user_id: object) -> RowMapping:
    return (
        connection.execute(
            text(
                "SELECT password_hash, is_active FROM auth_users WHERE id = :id FOR UPDATE"
            ),
            {"id": user_id},
        )
        .mappings()
        .one()
    )


def throttle(request: Request, action: str, limit: int) -> None:
    if not reserve_attempt(request.app.state.db, action, limit):
        raise HTTPException(
            429, "Too many attempts. Try again shortly.", headers={"Retry-After": "60"}
        )


@router.post("/login")
def login(payload: Login, request: Request, response: Response) -> SessionInfo:
    throttle(request, "login", 12)
    try:
        username = normalize_username(payload.username)
    except ValueError:
        username = ""
    db = request.app.state.db
    with db.connect() as connection:
        user = (
            connection.execute(
                text(
                    "SELECT id, password_hash, is_active FROM auth_users WHERE username = :username"
                ),
                {"username": username},
            )
            .mappings()
            .one_or_none()
        )
    matches = password_matches(
        user["password_hash"] if user else dummy_hash(),
        payload.password.get_secret_value(),
    )
    with db.begin() as connection:
        if user is not None and matches and user["is_active"]:
            locked = lock_user(connection, user["id"])
            if locked["is_active"] and locked["password_hash"] == user["password_hash"]:
                connection.execute(
                    text("""
                        UPDATE auth_sessions SET revoked_at = statement_timestamp()
                        WHERE token_hash = :old AND user_id = :id AND revoked_at IS NULL
                    """),
                    {
                        "old": token_digest(
                            request.cookies.get(cookie_name(request.app.state.settings))
                        ),
                        "id": user["id"],
                    },
                )
                token, csrf, expires = create_session(connection, user["id"])
                record(connection, "login", "success", user["id"])
            else:
                token = None
        else:
            token = None
        if token is None:
            record(connection, "login", "failure", user["id"] if user else None)
    if token is None:
        raise HTTPException(401, "Invalid username or password.")
    write_cookie(request, response, token)
    return SessionInfo(username=username, csrf_token=csrf, expires_at=expires)


@router.get("/me")
def me(request: Request) -> SessionInfo:
    with request.app.state.db.connect() as connection:
        session = require_session(connection, request)
        return SessionInfo.model_validate(session)


@router.get("/events")
def events(request: Request) -> list[AuthEvent]:
    with request.app.state.db.connect() as connection:
        require_session(connection, request)
        return [
            AuthEvent.model_validate(event)
            for event in connection.execute(
                text(
                    "SELECT event_type, occurred_at, outcome FROM auth_events ORDER BY id DESC LIMIT 50"
                )
            ).mappings()
        ]


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    with request.app.state.db.begin() as connection:
        session = require_session(connection, request, csrf=True)
        lock_user(connection, session["user_id"])
        session = require_session(connection, request, csrf=True)
        connection.execute(
            text(
                "UPDATE auth_sessions SET revoked_at = statement_timestamp() WHERE id = :id"
            ),
            {"id": session["id"]},
        )
        record(connection, "logout", "success", session["user_id"])
    write_cookie(request, response, None)


@router.post("/change-password", status_code=204)
def change_password(
    payload: PasswordChange, request: Request, response: Response
) -> None:
    db = request.app.state.db
    with db.connect() as connection:
        session = require_session(connection, request, csrf=True)
        previous = connection.execute(
            text("SELECT password_hash FROM auth_users WHERE id = :id"),
            {"id": session["user_id"]},
        ).scalar_one()
    throttle(request, "password_change", 6)
    matches = password_matches(previous, payload.current_password.get_secret_value())
    if matches:
        replacement = hasher.hash(payload.new_password.get_secret_value())

    with db.begin() as connection:
        locked = lock_user(connection, session["user_id"])
        session = require_session(connection, request, csrf=True)
        if locked["password_hash"] != previous:
            raise HTTPException(401, "Sign in required.")
        if matches:
            update_password(connection, session["user_id"], replacement)
        record(
            connection,
            "password_change",
            "success" if matches else "failure",
            session["user_id"],
        )
    if not matches:
        raise HTTPException(400, "Current password is incorrect.")
    write_cookie(request, response, None)
