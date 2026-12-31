"""HTTPS-only management API application factory."""

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Any, Self
from urllib.parse import quote, urlsplit, urlunsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, Security, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from tortoise.exceptions import DBConnectionError, DoesNotExist, IntegrityError, OperationalError
from tortoise.transactions import in_transaction
from uvicorn import Config, Server

from auth_guide.accounts import (
    AccountRecord,
    AccountStore,
    AccountTokenRecord,
    Grant,
    generate_account_token,
    resolve_account_token,
)
from auth_guide.accounts.application_data import (
    DataValidationError,
    decode_application_json,
    patch_application_data,
    read_application_data,
    replace_application_data,
)
from auth_guide.accounts.models import AccountExpiryTimezoneError, SessionRecord, normalise_account_email
from auth_guide.accounts.sessions import SessionService
from auth_guide.accounts.signup import valid_signup_name, valid_signup_password
from auth_guide.accounts.verification import EmailVerificationService, InactiveVerificationAccountError
from auth_guide.background_email import BackgroundEmail
from auth_guide.browser_csrf import issue_csrf_token, validate_csrf_token
from auth_guide.email_delivery import EmailDeliveryError
from auth_guide.email_templates import EmailRenderer
from auth_guide.endpoint_paths import (
    DEFAULT_API_PREFIX,
    DEFAULT_API_VERSION,
    DEFAULT_BROWSER_PREFIX,
    LEGACY_GUIDE_AUTHENTICATION,
    EndpointPaths,
)
from auth_guide.tls import LocalCertificateAuthority


class RequestBodyLimit:
    """Reject oversized HTTP bodies before invoking application endpoints."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def reject(*, unread: bool) -> None:
            headers = {"Connection": "close"} if unread and scope.get("http_version") in {"1.0", "1.1"} else None
            await PlainTextResponse("Request body too large", status_code=413, headers=headers)(scope, receive, send)

        lengths = [value for name, value in scope["headers"] if name.lower() == b"content-length"]
        if len(lengths) == 1 and lengths[0].isdigit():
            declared = lengths[0].lstrip(b"0") or b"0"
            maximum = str(self.limit).encode("ascii")
            if len(declared) > len(maximum) or (len(declared) == len(maximum) and declared > maximum):
                await reject(unread=True)
                return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.limit:
                await reject(unread=message.get("more_body", False))
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


async def _raw_path_suffix(raw_path: bytes, prefix: str) -> bytes | None:
    """Return the encoded suffix following a decoded route prefix."""
    index = 0
    hexadecimal = b"0123456789abcdefABCDEF"
    for expected in prefix.encode("utf-8"):
        if index >= len(raw_path):
            return None
        actual = raw_path[index]
        if (
            actual == ord("%")
            and index + 2 < len(raw_path)
            and raw_path[index + 1] in hexadecimal
            and raw_path[index + 2] in hexadecimal
        ):
            actual = int(raw_path[index + 1 : index + 3], 16)
            index += 3
        else:
            index += 1
        if actual != expected:
            return None
    return raw_path[index:]


class AccountResponse(BaseModel):
    """Non-secret account metadata returned by the management API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    email_verified: bool
    grants: list[str]
    created_at: datetime
    expires_at: datetime | None
    full_name: str | None
    must_change_password: bool


class TokenResponse(BaseModel):
    """Non-secret metadata for a single account token."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    label: str
    scopes: list[str]
    created_at: datetime


class RequestModel(BaseModel):
    """Reject fields outside the provider's public management contract."""

    model_config = ConfigDict(extra="forbid")


class PasswordRecoveryRequest(RequestModel):
    """Request a password-recovery message."""

    email: str


class PasswordRecoveryCompletion(RequestModel):
    """A one-time recovery code and replacement password."""

    code: str
    password: str = Field(min_length=12)


class PasswordLoginRequest(RequestModel):
    """Credentials for an interactive password login."""

    email: str
    password: str
    verification_code: str | None = None


class NotificationAcknowledgementRequest(RequestModel):
    """Acknowledge notification identifiers returned by session inspection."""

    ids: list[UUID]


class TokenCreationRequest(RequestModel):
    """Request body for a new self-service or delegated account token."""

    label: str = Field(min_length=1)
    scopes: list[Grant]
    account_id: UUID | None = None
    account_email: str | None = None


class TokenCreationResponse(TokenResponse):
    """A newly issued token, including its once-only raw bearer value."""

    token: str


class TokenLabelUpdate(RequestModel):
    """The only mutable account-token property."""

    label: str = Field(min_length=1)


class AccountCreationRequest(RequestModel):
    """Privileged account creation input."""

    email: str
    grants: list[Grant]
    full_name: str | None = None
    expires_at: datetime | None = None
    password: str = Field(min_length=12)


class SignupRequest(RequestModel):
    """Public signup fields; provider-owned fields cannot be supplied."""

    email: str
    password: str
    full_name: str | None = None


class AccountSelfUpdate(RequestModel):
    """Fields an active account may update on itself."""

    email: str | None = None
    full_name: str | None = None


class AccountManagementUpdate(RequestModel):
    """Fields an account manager may alter on another account."""

    grants: list[Grant] | None = None
    add_grants: list[Grant] | None = None
    remove_grants: list[Grant] | None = None
    reactivate: bool | None = None

    @model_validator(mode="after")
    def validate_grant_operation(self) -> Self:
        """Keep complete replacement distinct from atomic grant deltas."""
        if "grants" in self.model_fields_set and (
            "add_grants" in self.model_fields_set or "remove_grants" in self.model_fields_set
        ):
            raise ValueError("Grant replacement cannot be combined with grant deltas")
        return self


class SelfPasswordUpdate(RequestModel):
    """Password replacement with current-password authentication."""

    current_password: str
    password: str = Field(min_length=12)


class PasswordUpdate(RequestModel):
    """A password replacement submitted through the HTTPS control plane."""

    password: str = Field(min_length=12)


def _account_validation_detail(error: ValueError) -> str:
    """Keep safe, actionable account-validation diagnostics at the API boundary."""
    if isinstance(error, AccountExpiryTimezoneError):
        return str(error)
    return "Account values are invalid"


def _require_timezone_aware_expiry(expires_at: datetime | None) -> None:
    """Reject an API expiry whose parsed timestamp omitted a timezone."""
    if expires_at is not None and (expires_at.tzinfo is None or expires_at.utcoffset() is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Account expiry must include a timezone",
        )


class GuideAuthenticationResponse(BaseModel):
    """The limited provider decision consumed by the future Guide adapter."""

    account_id: UUID
    scopes: list[str]


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """An active account authenticated by one of its presented tokens."""

    account: AccountRecord
    token: AccountTokenRecord


bearer_scheme = HTTPBearer(auto_error=False)


def token_response(token: AccountTokenRecord) -> TokenResponse:
    """Return the non-secret token representation for an eager-loaded token."""
    return TokenResponse(
        id=token.id,
        account_id=token.account.id,
        label=token.label,
        scopes=list(token.account.grants) if token.session_bound else token.scopes,
        created_at=token.created_at,
    )


def create_management_application(
    account_store: AccountStore | None = None,
    session_service: SessionService | None = None,
    verification_service: EmailVerificationService | None = None,
    login_url: str | None = None,
    reset_url: str | None = None,
    signup_enabled: bool = False,
    signup_dictionary: set[str] | frozenset[str] | None = None,
    *,
    api_prefix: str = DEFAULT_API_PREFIX,
    browser_prefix: str = DEFAULT_BROWSER_PREFIX,
    api_version: str = DEFAULT_API_VERSION,
    csrf_signing_key: str | None = None,
    request_body_limit_bytes: int = 100_000,
) -> FastAPI:
    """Create the provider's versioned management API application."""
    application = FastAPI(
        title="auth-guide management API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.add_middleware(RequestBodyLimit, limit=request_body_limit_bytes)

    paths = EndpointPaths(api_prefix, browser_prefix, api_version)
    application.state.csrf_signing_key = csrf_signing_key
    provider_router = APIRouter(prefix=paths.api)
    browser_router = APIRouter(prefix=paths.browser)

    @application.middleware("http")
    async def prevent_session_response_caching(request: Request, call_next):
        response = await call_next(request)
        if request.url.path == paths.browser or request.url.path.startswith(f"{paths.browser}/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> Response:
        headers = {}
        if request.url.path == paths.browser or request.url.path.startswith(f"{paths.browser}/"):
            headers["Cache-Control"] = "no-store"
        return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
        if request.url.path == f"{paths.api}/password-recovery/complete":
            return JSONResponse(status_code=422, content={"detail": "Invalid recovery request"})
        if request.url.path.startswith(f"{paths.api}/accounts/") and request.url.path.endswith("/password"):
            return JSONResponse(status_code=422, content={"detail": "Invalid password request"})
        return await request_validation_exception_handler(request, exc)

    @application.exception_handler(DataValidationError)
    async def handle_application_data_error(_request: Request, error: DataValidationError) -> Response:
        return JSONResponse(status_code=422, content={"detail": {"code": error.code}})

    sessions = session_service or SessionService()
    dispatcher = BackgroundEmail()
    application.state.delivery_dispatcher = dispatcher
    application.state.signup_enabled = signup_enabled

    async def notify_password_change(account: AccountRecord) -> None:
        delivery = verification_service.delivery if verification_service else None
        if delivery is None:
            logging.getLogger(__name__).warning("Password change notification could not be delivered")
            return
        try:
            renderer = verification_service.renderer if verification_service else None
            if renderer is None:
                async with EmailRenderer() as temporary_renderer:
                    message = await temporary_renderer.render(
                        "password-changed", delivery.sender, account.email, name=account.full_name or ""
                    )
            else:
                message = await renderer.render(
                    "password-changed", delivery.sender, account.email, name=account.full_name or ""
                )
            await delivery.send(message, [account.email])
        except EmailDeliveryError:
            logging.getLogger(__name__).warning("Password change notification could not be delivered")
            return

    async def password_change_response(account: AccountRecord) -> AccountResponse:
        dispatcher.submit(notify_password_change(account))
        return AccountResponse.model_validate(account)

    @browser_router.get("/email-verification/confirm")
    async def confirm_email(request: Request) -> Response:
        if verification_service is None or login_url is None:
            raise HTTPException(status_code=503, detail="Email verification is unavailable")
        nonce = request.query_params.get("nonce", "")
        response = RedirectResponse(
            login_url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
        )
        response.set_cookie(
            "verification_code",
            quote(nonce, safe=""),
            max_age=300,
            secure=True,
            httponly=False,
            samesite="lax",
            path="/",
        )
        return response

    @browser_router.get("/password-recovery/confirm")
    async def hand_off_recovery_code(request: Request) -> Response:
        if reset_url is None:
            raise HTTPException(status_code=503, detail="Password recovery is unavailable")
        response = RedirectResponse(
            reset_url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
        )
        response.set_cookie(
            "recovery_code",
            quote(request.query_params.get("nonce", ""), safe=""),
            max_age=300,
            secure=True,
            httponly=False,
            samesite="lax",
            path="/",
        )
        return response

    async def require_principal(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)],
    ) -> AuthenticatedPrincipal:
        """Resolve the request's bearer to a current active account token."""
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Bearer authentication is required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = await resolve_account_token(credentials.credentials)
        if token is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Bearer authentication is invalid",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return AuthenticatedPrincipal(account=token.account, token=token)

    async def require_store() -> AccountStore:
        """Require the explicit, already-started account-store runtime."""
        if account_store is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Account storage is unavailable",
            )
        return account_store

    async def require_account_grant(
        grant: Grant,
        principal: AuthenticatedPrincipal,
    ) -> AuthenticatedPrincipal:
        """Require a capability on both the account and its presented token."""
        if grant not in principal.token.scopes or not principal.account.has_grant(grant):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token does not permit this operation")
        return principal

    async def require_accounts_manage(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> AuthenticatedPrincipal:
        """Require account-management authority for a privileged mutation."""
        return await require_account_grant(Grant.ACCOUNTS_MANAGE, principal)

    @provider_router.get("/accounts/me/data", response_model=dict[str, Any])
    async def read_account_data(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
        fields: Annotated[str | None, Query()] = None,
    ) -> dict[str, object]:
        """Read application-owned data for the authenticated account."""
        return await read_application_data(principal.account, fields)

    @provider_router.put(
        "/accounts/me/data",
        status_code=204,
        openapi_extra={
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}}
        },
    )
    async def replace_account_data(
        request: Request,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> None:
        """Replace the authenticated account's complete application data object."""
        replacement = await decode_application_json(await request.body())
        await replace_application_data(principal.account, replacement, token_id=principal.token.id)

    @provider_router.patch(
        "/accounts/me/data",
        status_code=204,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json-patch+json": {"schema": {"type": "array", "items": {"type": "object"}}}},
            }
        },
    )
    async def patch_account_data(
        request: Request,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> None:
        """Apply an RFC 6902 patch to the authenticated account's application data."""
        operations = await decode_application_json(await request.body(), error_code="invalid_patch")
        await patch_application_data(principal.account, operations, token_id=principal.token.id)

    async def resolve_managed_data_account(account_id: UUID, principal: AuthenticatedPrincipal) -> AccountRecord:
        if account_id == principal.account.id:
            return principal.account
        allowed = (Grant.GUIDE_ADMIN, Grant.ACCOUNTS_MANAGE)
        if not any(grant in principal.token.scopes and principal.account.has_grant(grant) for grant in allowed):
            raise HTTPException(status_code=403, detail="Token does not permit this operation")
        account = await AccountRecord.get_or_none(id=account_id)
        if account is None:
            raise HTTPException(status_code=404, detail="Account does not exist")
        return account

    @provider_router.get("/accounts/{account_id}/data", response_model=dict[str, Any])
    async def read_managed_account_data(
        account_id: UUID,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
        fields: Annotated[str | None, Query()] = None,
    ) -> dict[str, object]:
        """Read the selected account's application data when authorised."""
        return await read_application_data(await resolve_managed_data_account(account_id, principal), fields)

    @provider_router.put(
        "/accounts/{account_id}/data",
        status_code=204,
        openapi_extra={
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}}
        },
    )
    async def replace_managed_account_data(
        account_id: UUID, request: Request, principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)]
    ) -> None:
        """Replace the selected account's application data when authorised."""
        account = await resolve_managed_data_account(account_id, principal)
        await replace_application_data(
            account, await decode_application_json(await request.body()), token_id=principal.token.id
        )

    @provider_router.patch(
        "/accounts/{account_id}/data",
        status_code=204,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json-patch+json": {"schema": {"type": "array", "items": {"type": "object"}}}},
            }
        },
    )
    async def patch_managed_account_data(
        account_id: UUID, request: Request, principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)]
    ) -> None:
        """Patch the selected account's application data when authorised."""
        account = await resolve_managed_data_account(account_id, principal)
        await patch_application_data(
            account,
            await decode_application_json(await request.body(), error_code="invalid_patch"),
            token_id=principal.token.id,
        )

    @application.post(LEGACY_GUIDE_AUTHENTICATION, response_model=GuideAuthenticationResponse)
    @provider_router.post("/authenticate", response_model=GuideAuthenticationResponse)
    async def authenticate_for_guide(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> GuideAuthenticationResponse:
        """Return the minimal Guide-facing decision for one valid bearer."""
        scopes = ["admin"] if principal.account.has_grant(Grant.GUIDE_ADMIN) else []
        return GuideAuthenticationResponse(account_id=principal.account.id, scopes=scopes)

    @provider_router.post("/password-recovery", status_code=202)
    async def request_password_recovery(request: PasswordRecoveryRequest) -> dict:
        order = verification_service.reserve_request() if verification_service is not None else None
        try:
            email = await normalise_account_email(request.email)
        except ValueError:
            email = None
        account = await AccountRecord.get_or_none(email_comparison=email["email_comparison"]) if email else None
        if account is not None and verification_service is not None:
            try:
                prepared = await verification_service.prepare_issue(
                    account, purpose="password_recovery", request_order=order
                )
                if prepared is not None:
                    dispatcher.submit(verification_service.send_prepared(prepared))
            except (EmailDeliveryError, InactiveVerificationAccountError, DoesNotExist):
                logging.getLogger(__name__).warning("Password recovery message could not be delivered")
        return {"status": "accepted"}

    @provider_router.post("/password-recovery/complete")
    async def complete_password_recovery(
        request: PasswordRecoveryCompletion, store: Annotated[AccountStore, Depends(require_store)]
    ) -> dict:
        account = await store.recover_password(request.code, request.password, sessions)
        if account is None:
            raise HTTPException(status_code=401, detail="Recovery is invalid")
        dispatcher.submit(notify_password_change(account))
        return {"status": "password_changed"}

    async def perform_password_login(request: PasswordLoginRequest, response: Response, store: AccountStore) -> dict:
        order = verification_service.reserve_request() if verification_service is not None else None
        try:
            email = await normalise_account_email(request.email)
        except ValueError:
            email = None
        account = (
            await AccountRecord.including_inactive().get_or_none(email_comparison=email["email_comparison"])
            if email
            else None
        )
        if not await store.verify_password(account, request.password):
            raise HTTPException(status_code=401, detail="Login is invalid")
        if account is None:
            raise HTTPException(status_code=401, detail="Login is invalid")
        authenticated_account = account
        if request.verification_code is not None:
            if verification_service is None:
                raise HTTPException(status_code=503, detail="Email verification is unavailable")
            if not await verification_service.confirm(account, request.verification_code):
                raise HTTPException(status_code=401, detail="Login is invalid")
            try:
                account = await AccountRecord.including_inactive().get(id=account.id)
            except DoesNotExist:
                raise HTTPException(status_code=401, detail="Login is invalid") from None
        if not account.email_verified:
            if verification_service is None:
                raise HTTPException(status_code=503, detail="Email verification is unavailable")
            try:
                prepared = await verification_service.prepare_issue(account, request_order=order)
                if prepared is not None:
                    dispatcher.submit(verification_service.send_prepared(prepared))
            except (InactiveVerificationAccountError, DoesNotExist):
                raise HTTPException(status_code=401, detail="Login is invalid") from None
            except EmailDeliveryError:
                logging.getLogger(__name__).warning("Verification email could not be handed off")
            response.status_code = 202
            response.headers["Cache-Control"] = "no-store"
            return {"status": "verification_requested"}
        try:
            browser_result = await sessions.create_browser(authenticated_account, authenticated_login=True)
            response.set_cookie(
                "__Host-session",
                browser_result.access_token,
                max_age=int(sessions.browser_idle_lifetime.total_seconds()),
                secure=True,
                httponly=True,
                samesite="lax",
                path="/",
            )
            if csrf_signing_key is not None:
                response.set_cookie(
                    "__Host-csrf",
                    issue_csrf_token(csrf_signing_key, browser_result.access_token, "session"),
                    secure=True,
                    httponly=False,
                    samesite="lax",
                    path="/",
                )
            response.delete_cookie("__Host-login", secure=True, httponly=True, samesite="lax", path="/")
            response.headers["Cache-Control"] = "no-store"
            return {"must_change_password": account.must_change_password}
        except (ValueError, DoesNotExist):
            raise HTTPException(status_code=401, detail="Login is invalid") from None

    @provider_router.get("/accounts/me", response_model=AccountResponse)
    async def read_own_account(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> AccountRecord:
        """Return the caller's complete account record."""
        return principal.account

    @provider_router.patch("/accounts/me", response_model=AccountResponse)
    async def update_own_account(
        update: AccountSelfUpdate,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> AccountRecord:
        """Update only the caller's own profile metadata."""
        account = principal.account
        update_fields: list[str] = []
        if "email" in update.model_fields_set:
            account.email = update.email or ""
            update_fields.append("email")
        if "full_name" in update.model_fields_set:
            account.update_from_dict({"full_name": update.full_name})
            update_fields.append("full_name")
        if not update_fields:
            return account
        try:
            await account.save(update_fields=update_fields)
        except (IntegrityError, ValueError) as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Account profile update is invalid",
            ) from error
        return account

    @provider_router.post("/accounts/me/password", response_model=AccountResponse)
    async def replace_own_password(
        update: SelfPasswordUpdate,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
        store: Annotated[AccountStore, Depends(require_store)],
    ) -> AccountResponse:
        """Replace the caller's password and clear its change requirement."""
        if not await store.change_password(
            principal.account,
            update.current_password,
            update.password,
            sessions,
            preserve_token_id=principal.token.id if principal.token.session_bound else None,
        ):
            raise HTTPException(status_code=401, detail="Password is invalid")
        return await password_change_response(principal.account)

    @provider_router.post("/accounts/me/close", response_model=AccountResponse)
    async def close_own_account(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> AccountRecord:
        """Close the caller's account by making it immediately inactive."""
        principal.account.expires_at = datetime.now(timezone.utc)
        await principal.account.save(update_fields=["expires_at"])
        return principal.account

    async def resolve_account_by_email(email: str) -> AccountRecord:
        """Resolve one complete account record from its validated email selector."""
        try:
            normalised_email = await normalise_account_email(email)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Account email is invalid"
            ) from error
        account = await AccountRecord.including_inactive().get_or_none(
            email_comparison=normalised_email["email_comparison"]
        )
        if account is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")
        return account

    async def resolve_account_by_id(account_id: UUID) -> AccountRecord:
        """Resolve one complete account record from its immutable UUID selector."""
        account = await AccountRecord.including_inactive().get_or_none(id=account_id)
        if account is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")
        return account

    async def update_managed_account(
        update: AccountManagementUpdate,
        *,
        account_id: UUID | None = None,
        email: str | None = None,
    ) -> AccountRecord:
        """Atomically apply a complete grant replacement or grant deltas."""
        email_comparison: str | None = None
        if email is not None:
            try:
                email_comparison = (await normalise_account_email(email))["email_comparison"]
            except ValueError as error:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Account email is invalid",
                ) from error

        async with in_transaction() as connection:
            accounts = AccountRecord.including_inactive().using_db(connection).select_for_update()
            if account_id is not None:
                account = await accounts.get_or_none(id=account_id)
            else:
                account = await accounts.get_or_none(email_comparison=email_comparison)
            if account is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")

            update_fields: list[str] = []
            if "grants" in update.model_fields_set:
                account.grants = update.grants or []
                update_fields.append("grants")
            elif "add_grants" in update.model_fields_set or "remove_grants" in update.model_fields_set:
                grants = set(account.grants)
                grants.update(str(grant) for grant in update.add_grants or [])
                grants.difference_update(str(grant) for grant in update.remove_grants or [])
                account.grants = sorted(grants)
                update_fields.append("grants")
            if update.reactivate is True:
                account.expires_at = None
                update_fields.append("expires_at")
            if update_fields:
                try:
                    await account.save(using_db=connection, update_fields=update_fields)
                except ValueError as error:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=_account_validation_detail(error),
                    ) from error
            return account

    @provider_router.get("/accounts", response_model=list[AccountResponse] | AccountResponse)
    async def list_accounts(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
        email: Annotated[str | None, Query()] = None,
    ) -> list[AccountRecord] | AccountRecord:
        """List every account, including inactive records, for account readers."""
        if email is not None:
            try:
                email_comparison = (await normalise_account_email(email))["email_comparison"]
            except ValueError as error:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Account email is invalid"
                ) from error
            if email_comparison == principal.account.email_comparison:
                return principal.account
            await require_account_grant(Grant.ACCOUNTS_READ, principal)
            return await resolve_account_by_email(email)
        await require_account_grant(Grant.ACCOUNTS_READ, principal)
        return await AccountRecord.including_inactive().order_by("email_comparison")

    @provider_router.patch("/accounts", response_model=AccountResponse)
    async def manage_account_by_email(
        update: AccountManagementUpdate,
        email: Annotated[str, Query()],
        _: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
    ) -> AccountRecord:
        """Apply privileged account changes using an email selector."""
        return await update_managed_account(update, email=email)

    @provider_router.post("/accounts/password", response_model=AccountResponse)
    async def reset_account_password_by_email(
        update: PasswordUpdate,
        email: Annotated[str, Query()],
        principal: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
        store: Annotated[AccountStore, Depends(require_store)],
    ) -> AccountResponse:
        """Reset an account password using an email selector."""
        account = await resolve_account_by_email(email)
        await store.reset_password(
            account,
            update.password,
            sessions=sessions,
            preserve_token_id=principal.token.id if principal.token.session_bound else None,
        )
        return await password_change_response(account)

    @provider_router.delete("/accounts", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_account_by_email(
        email: Annotated[str, Query()],
        _: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
    ) -> None:
        """Permanently delete an account using an email selector."""
        await (await resolve_account_by_email(email)).delete()

    @provider_router.post("/accounts/signup", status_code=202)
    async def public_signup(request: Request) -> dict:
        """Create an unprivileged account and hand off email verification."""
        if not signup_enabled:
            raise HTTPException(status_code=403, detail="Signup is disabled")
        if (
            signup_dictionary is None
            or verification_service is None
            or verification_service.delivery is None
            or not verification_service.public_url
        ):
            raise HTTPException(status_code=503, detail="Signup is unavailable")
        try:
            supplied = SignupRequest.model_validate(await request.json())
            email = await normalise_account_email(supplied.email)
            if not await valid_signup_password(supplied.password, signup_dictionary) or not await valid_signup_name(
                supplied.full_name
            ):
                raise ValueError("Invalid signup")
        except (ValueError, ValidationError, UnicodeError):
            raise HTTPException(status_code=422, detail="Invalid signup request") from None
        store = await require_store()
        account = AccountRecord(email=email["email"], grants=[], full_name=supplied.full_name)
        try:
            await store.create_signup_account(account, supplied.password)
        except (ValueError, IntegrityError):
            raise HTTPException(status_code=422, detail="Invalid signup request") from None
        try:
            prepared = await verification_service.prepare_issue(account)
            if prepared is not None:
                dispatcher.submit(verification_service.send_prepared(prepared))
        except EmailDeliveryError:
            logging.getLogger(__name__).warning("Verification email could not be handed off")
        return {"status": "verification_requested"}

    @provider_router.get("/accounts/{account_id}", response_model=AccountResponse)
    async def read_account(
        account_id: UUID,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> AccountRecord:
        """Read own account or any account when the token permits account reads."""
        if account_id == principal.account.id:
            return principal.account
        await require_account_grant(Grant.ACCOUNTS_READ, principal)
        account = await AccountRecord.including_inactive().get_or_none(id=account_id)
        if account is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")
        return account

    @provider_router.post("/accounts", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
    async def create_account(
        request: AccountCreationRequest,
        _: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
        store: Annotated[AccountStore, Depends(require_store)],
    ) -> AccountRecord:
        """Create a new account with its complete grant set and initial password."""
        _require_timezone_aware_expiry(request.expires_at)
        account = AccountRecord(
            email=request.email,
            grants=request.grants,
            full_name=request.full_name,
            expires_at=request.expires_at,
        )
        try:
            await store.create_account(account, request.password)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=_account_validation_detail(error),
            ) from error
        except IntegrityError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Account email already exists") from error
        return account

    @provider_router.patch("/accounts/{account_id}", response_model=AccountResponse)
    async def manage_account(
        account_id: UUID,
        update: AccountManagementUpdate,
        _: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
    ) -> AccountRecord:
        """Mutate grants or reactivate another account without editing its profile."""
        return await update_managed_account(update, account_id=account_id)

    @provider_router.post("/accounts/{account_id}/password", response_model=AccountResponse)
    async def reset_account_password(
        account_id: UUID,
        update: PasswordUpdate,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
        store: Annotated[AccountStore, Depends(require_store)],
    ) -> AccountResponse:
        """Reset another account's password and require it to be changed."""
        account = await AccountRecord.including_inactive().get_or_none(id=account_id)
        if account is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")
        await store.reset_password(
            account,
            update.password,
            sessions=sessions,
            preserve_token_id=principal.token.id if principal.token.session_bound else None,
        )
        return await password_change_response(account)

    @provider_router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_account(
        account_id: UUID,
        _: Annotated[AuthenticatedPrincipal, Depends(require_accounts_manage)],
    ) -> None:
        """Permanently remove an account under administrator authority."""
        account = await AccountRecord.including_inactive().get_or_none(id=account_id)
        if account is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account does not exist")
        await account.delete()

    @provider_router.get("/tokens", response_model=list[TokenResponse])
    async def list_tokens(
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
        account_id: Annotated[UUID | None, Query()] = None,
        account_email: Annotated[str | None, Query()] = None,
    ) -> list[TokenResponse]:
        """List own token metadata, or another account's with token management."""
        if account_id is not None and account_email is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Specify one account selector"
            )
        if account_id is not None or account_email is not None:
            await require_account_grant(Grant.TOKENS_MANAGE, principal)
        target_account_id = principal.account.id
        if account_id is not None:
            target_account_id = (await resolve_account_by_id(account_id)).id
        if account_email is not None:
            target_account_id = (await resolve_account_by_email(account_email)).id
        tokens = (
            await AccountTokenRecord.filter(account__id=target_account_id)
            .select_related("account")
            .order_by("created_at")
        )
        return [token_response(token) for token in tokens]

    @provider_router.post("/tokens", response_model=TokenCreationResponse, status_code=status.HTTP_201_CREATED)
    async def create_token(
        request: TokenCreationRequest,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> TokenCreationResponse:
        """Create a scope-limited token for the caller or a managed account."""
        if request.account_id is not None and request.account_email is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Specify one account selector"
            )
        if request.account_id is not None or request.account_email is not None:
            await require_account_grant(Grant.TOKENS_MANAGE, principal)
        target_account_id = principal.account.id
        if request.account_id is not None:
            target_account_id = (await resolve_account_by_id(request.account_id)).id
        if request.account_email is not None:
            target_account_id = (await resolve_account_by_email(request.account_email)).id
        if target_account_id == principal.account.id:
            account = principal.account
        else:
            account = await AccountRecord.get_or_none(id=target_account_id)
            if account is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active account does not exist")
        requested_scopes = {str(scope) for scope in request.scopes}
        if not requested_scopes.issubset(principal.token.scopes) or not requested_scopes.issubset(account.grants):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token scopes exceed delegated authority")
        issued_token = await generate_account_token()
        token = await AccountTokenRecord.create(
            account=account,
            label=request.label,
            verifier=issued_token.verifier,
            scopes=sorted(requested_scopes),
        )
        return TokenCreationResponse(**token_response(token).model_dump(), token=issued_token.raw_value)

    @provider_router.patch("/tokens/{token_id}", response_model=TokenResponse)
    async def relabel_token(
        token_id: UUID,
        update: TokenLabelUpdate,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> TokenResponse:
        """Relabel an owned token or one visible through token management."""
        token = await AccountTokenRecord.all().select_related("account").get_or_none(id=token_id)
        if token is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token does not exist")
        if token.account.id != principal.account.id:
            await require_account_grant(Grant.TOKENS_MANAGE, principal)
        token.label = update.label
        await token.save(update_fields=["label"])
        return token_response(token)

    @provider_router.delete("/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def revoke_token(
        token_id: UUID,
        principal: Annotated[AuthenticatedPrincipal, Depends(require_principal)],
    ) -> None:
        """Permanently revoke an owned token or a managed account token."""
        token = await AccountTokenRecord.all().select_related("account").get_or_none(id=token_id)
        if token is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token does not exist")
        if token.account.id != principal.account.id:
            await require_account_grant(Grant.TOKENS_MANAGE, principal)
        await token.delete()

    def check_browser_csrf(request: Request, binding: str, purpose: str) -> str:
        cookie = request.cookies.get("__Host-csrf", "")
        header = request.headers.get("X-CSRF-Token", "")
        if (
            csrf_signing_key is None
            or not cookie
            or not header
            or not secrets.compare_digest(cookie.encode(), header.encode())
        ):
            return "invalid"
        return validate_csrf_token(
            csrf_signing_key, binding, purpose, cookie, lifetime=300 if purpose == "login" else None
        )

    async def resolve_browser_session(request: Request, credential: str):
        csrf_cookie = request.cookies.get("__Host-csrf", "")
        if not csrf_cookie or csrf_signing_key is None:
            return None
        if validate_csrf_token(csrf_signing_key, credential, "session", csrf_cookie) != "valid":
            return None
        try:
            if (
                request.method not in {"GET", "HEAD", "OPTIONS"}
                and check_browser_csrf(request, credential, "session") != "valid"
            ):
                return await sessions.resolve_browser(credential, renew=False)
            return await sessions.resolve_browser(credential)
        except (OperationalError, DBConnectionError, OSError):
            raise HTTPException(status_code=503, detail="Session storage is unavailable") from None

    async def resolve_browser_data_session(request: Request, response: Response) -> SessionRecord | Response:
        credential = request.cookies.get("__Host-session", "")
        session = await resolve_browser_session(request, credential) if credential else None
        if session is None:
            invalid = JSONResponse(status_code=401, content={"detail": "Session is invalid"})
            if credential:
                invalid.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
            return invalid
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and check_browser_csrf(request, credential, "session") != "valid"
        ):
            return JSONResponse(status_code=403, content={"detail": "Invalid CSRF token"})
        response.set_cookie(
            "__Host-session",
            credential,
            max_age=int(sessions.browser_idle_lifetime.total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return session

    @browser_router.get("/session/data", response_model=dict[str, Any])
    async def read_session_data(
        request: Request,
        response: Response,
        fields: Annotated[str | None, Query()] = None,
    ) -> dict[str, object] | Response:
        """Read application-owned data for the current cookie-authenticated session."""
        session = await resolve_browser_data_session(request, response)
        if isinstance(session, Response):
            return session
        return await read_application_data(session, fields)

    @browser_router.put(
        "/session/data",
        status_code=204,
        response_model=None,
        openapi_extra={
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}}
        },
    )
    async def replace_session_data(request: Request, response: Response) -> Response | None:
        """Replace the current session's complete application data object."""
        session = await resolve_browser_data_session(request, response)
        if isinstance(session, Response):
            return session
        replacement = await decode_application_json(await request.body())
        await replace_application_data(session, replacement)
        return None

    @browser_router.patch(
        "/session/data",
        status_code=204,
        response_model=None,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json-patch+json": {"schema": {"type": "array", "items": {"type": "object"}}}},
            }
        },
    )
    async def patch_session_data(request: Request, response: Response) -> Response | None:
        """Apply an RFC 6902 patch to the current session's application data."""
        session = await resolve_browser_data_session(request, response)
        if isinstance(session, Response):
            return session
        operations = await decode_application_json(await request.body(), error_code="invalid_patch")
        await patch_application_data(session, operations)
        return None

    @browser_router.get(
        "/session",
        responses={
            200: {
                "content": {
                    "application/json": {
                        "schema": {
                            "oneOf": [
                                {
                                    "type": "object",
                                    "required": ["authenticated"],
                                    "properties": {"authenticated": {"type": "boolean", "const": False}},
                                },
                                {
                                    "type": "object",
                                    "required": [
                                        "authenticated",
                                        "account_id",
                                        "grants",
                                        "notifications",
                                        "access_expires_at",
                                        "data",
                                    ],
                                    "properties": {
                                        "authenticated": {"type": "boolean", "const": True},
                                        "account_id": {"type": "string", "format": "uuid"},
                                        "grants": {"type": "array", "items": {"type": "string"}},
                                        "notifications": {
                                            "type": "array",
                                            "items": {
                                                "type": "object",
                                                "required": ["id", "type"],
                                                "properties": {
                                                    "id": {"type": "string", "format": "uuid"},
                                                    "type": {"type": "string"},
                                                },
                                            },
                                        },
                                        "access_expires_at": {"type": "string", "format": "date-time"},
                                        "data": {"type": "object", "additionalProperties": True},
                                    },
                                },
                            ],
                        }
                    }
                }
            }
        },
    )
    async def browser_session(request: Request, response: Response) -> dict:
        if csrf_signing_key is None:
            raise HTTPException(status_code=503, detail="Browser session is unavailable")
        credential = request.cookies.get("__Host-session", "")
        session = await resolve_browser_session(request, credential) if credential else None
        response.headers["Cache-Control"] = "no-store"
        if session is None:
            binding = secrets.token_urlsafe(32)
            response.set_cookie(
                "__Host-login", binding, max_age=300, secure=True, httponly=True, samesite="lax", path="/"
            )
            response.set_cookie(
                "__Host-csrf",
                issue_csrf_token(csrf_signing_key, binding, "login"),
                max_age=300,
                secure=True,
                samesite="lax",
                path="/",
            )
            if credential:
                response.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
            return {"authenticated": False}
        try:
            notifications = await sessions.list_notifications(session)
        except (OperationalError, DBConnectionError, OSError):
            raise HTTPException(status_code=503, detail="Session storage is unavailable") from None
        response.set_cookie(
            "__Host-session",
            credential,
            max_age=int(sessions.browser_idle_lifetime.total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return {
            "authenticated": True,
            "account_id": str(session.account.id),
            "grants": list(session.account.grants),
            "notifications": notifications,
            "access_expires_at": session.access_expires_at,
            "data": await read_application_data(session),
        }

    @browser_router.post("/session/notifications/acknowledge", status_code=204)
    async def acknowledge_browser_notifications(
        request: Request, response: Response, payload: NotificationAcknowledgementRequest
    ) -> Response:
        credential = request.cookies.get("__Host-session", "")
        session = await resolve_browser_session(request, credential) if credential else None
        if session is None:
            invalid = JSONResponse(status_code=401, content={"detail": "Session is invalid"})
            if credential:
                invalid.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
            return invalid
        if check_browser_csrf(request, credential, "session") != "valid":
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        try:
            await sessions.acknowledge_notifications(session, payload.ids)
        except (OperationalError, DBConnectionError, OSError):
            raise HTTPException(status_code=503, detail="Session storage is unavailable") from None
        response.set_cookie(
            "__Host-session",
            credential,
            max_age=int(sessions.browser_idle_lifetime.total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
            path="/",
        )
        response.status_code = 204
        return response

    @browser_router.post(
        "/session/login",
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": PasswordLoginRequest.model_json_schema()}},
            }
        },
    )
    async def browser_login(request: Request, response: Response) -> dict:
        binding = request.cookies.get("__Host-login", "")
        outcome = check_browser_csrf(request, binding, "login") if binding else "invalid"
        if outcome != "valid":
            raise HTTPException(
                status_code=403, detail="CSRF token expired" if outcome == "expired" else "Invalid CSRF token"
            )
        try:
            payload = PasswordLoginRequest.model_validate_json(await request.body())
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid login request") from None
        try:
            store = await require_store()
            return await perform_password_login(payload, response, store)
        except (OperationalError, DBConnectionError, OSError):
            raise HTTPException(status_code=503, detail="Session storage is unavailable") from None

    @browser_router.post("/session/logout", status_code=204)
    async def browser_logout(request: Request, response: Response) -> Response:
        credential = request.cookies.get("__Host-session", "")
        session = await resolve_browser_session(request, credential) if credential else None
        if session is None:
            invalid = JSONResponse(status_code=401, content={"detail": "Session is invalid"})
            if credential:
                invalid.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
            return invalid
        if check_browser_csrf(request, credential, "session") != "valid":
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        try:
            await sessions.revoke(session)
        except Exception:
            raise HTTPException(status_code=503, detail="Session is unavailable") from None
        response.headers["Cache-Control"] = "no-store"
        response.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
        response.delete_cookie("__Host-csrf", secure=True, samesite="lax", path="/")
        response.status_code = 204
        return response

    application.include_router(provider_router)
    application.include_router(browser_router)

    @application.api_route(
        f"{paths.browser}/{{provider_path:path}}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    async def forward_browser_request(request: Request, provider_path: str) -> Response:
        """Forward a browser request using only its server-held session bearer."""
        credential = request.cookies.get("__Host-session", "")
        session = await resolve_browser_session(request, credential) if credential else None
        if session is None or session.browser_api_token is None:
            response = JSONResponse(status_code=401, content={"detail": "Session is invalid"})
            if credential:
                response.delete_cookie("__Host-session", secure=True, httponly=True, samesite="lax", path="/")
            return response
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and check_browser_csrf(request, credential, "session") != "valid"
        ):
            return JSONResponse(status_code=403, content={"detail": "Invalid CSRF token"})
        if any(part in {".", ".."} for part in provider_path.split("/")):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        blocked = {
            "authorization",
            "cookie",
            "host",
            "connection",
            "transfer-encoding",
            "content-length",
            "keep-alive",
            "proxy-authenticate",
            "proxy-authorization",
            "te",
            "trailer",
            "upgrade",
        }
        blocked.update(
            part.strip().lower() for part in request.headers.get("connection", "").split(",") if part.strip()
        )
        headers = [(key, value) for key, value in request.headers.items() if key.lower() not in blocked]
        headers.append(("Authorization", f"Bearer {session.browser_api_token}"))
        raw_path = request.scope.get("raw_path")
        if raw_path is None:
            raw_path = quote(request.url.path, safe="/").encode("ascii")
        root_path = request.scope.get("root_path", "").rstrip("/")
        suffix = await _raw_path_suffix(raw_path, root_path + paths.browser)
        if suffix is None and root_path:
            suffix = await _raw_path_suffix(raw_path, paths.browser)
        if suffix is None:
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        provider_path_bytes = quote(paths.api, safe="/").encode("ascii") + suffix
        query_string = request.scope.get("query_string", b"")
        if query_string:
            provider_path_bytes += b"?" + query_string
        target = httpx.URL("https://provider", raw_path=provider_path_bytes)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="https://provider"
        ) as client:
            async with client.stream(
                request.method, target, headers=headers, content=await request.body()
            ) as forwarded:
                content = b"".join([chunk async for chunk in forwarded.aiter_raw()])
                response = Response(content=content, status_code=forwarded.status_code)
                hop_headers = {
                    b"connection",
                    b"transfer-encoding",
                    b"keep-alive",
                    b"proxy-authenticate",
                    b"proxy-authorization",
                    b"te",
                    b"trailer",
                    b"upgrade",
                }
                hop_headers.update(
                    part.strip().lower().encode()
                    for part in forwarded.headers.get("connection", "").split(",")
                    if part.strip()
                )
                response.raw_headers = [
                    (key, value) for key, value in forwarded.headers.raw if key.lower() not in hop_headers
                ]
                location = response.headers.get("location")
                if location and 300 <= response.status_code < 400:
                    parts = urlsplit(location)
                    local_origin = (not parts.scheme and not parts.netloc) or (
                        parts.scheme == "https" and parts.netloc == "provider"
                    )
                    if local_origin and (parts.path == paths.api or parts.path.startswith(f"{paths.api}/")):
                        browser_path = paths.browser + parts.path[len(paths.api) :]
                        response.headers["location"] = urlunsplit(("", "", browser_path, parts.query, parts.fragment))
        response.set_cookie(
            "__Host-session",
            credential,
            max_age=int(sessions.browser_idle_lifetime.total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return response

    legacy_routes = [
        route
        for route in application.routes
        if isinstance(route, APIRoute) and route.path == LEGACY_GUIDE_AUTHENTICATION
    ]

    @application.get(f"{api_prefix.rstrip('/')}/openapi.json", include_in_schema=False)
    async def provider_openapi() -> dict:
        """Describe the provider operations and the fixed Guide compatibility route."""
        return get_openapi(
            title="auth-guide provider API",
            version=application.version,
            routes=[*provider_router.routes, *legacy_routes],
        )

    @application.get(f"{browser_prefix.rstrip('/')}/openapi.json", include_in_schema=False)
    async def browser_openapi() -> dict:
        """Describe the currently available browser-facing operations."""
        document = get_openapi(
            title="auth-guide browser API", version=application.version, routes=browser_router.routes
        )
        provider = get_openapi(
            title="auth-guide provider API", version=application.version, routes=provider_router.routes
        )
        components = document.setdefault("components", {})
        for section, values in provider.get("components", {}).items():
            if section != "securitySchemes":
                components.setdefault(section, {}).update(values)
        components.setdefault("securitySchemes", {}).update(
            {
                "BrowserSession": {"type": "apiKey", "in": "cookie", "name": "__Host-session"},
                "BrowserCSRF": {"type": "apiKey", "in": "header", "name": "X-CSRF-Token"},
            }
        )
        document["paths"][f"{paths.browser}/session/login"]["post"]["security"] = [{"BrowserCSRF": []}]
        document["paths"][f"{paths.browser}/session/logout"]["post"]["security"] = [
            {"BrowserSession": [], "BrowserCSRF": []}
        ]
        document["paths"][f"{paths.browser}/session/notifications/acknowledge"]["post"]["security"] = [
            {"BrowserSession": [], "BrowserCSRF": []}
        ]
        for method, operation in document["paths"][f"{paths.browser}/session/data"].items():
            operation["security"] = [{"BrowserSession": [], **({"BrowserCSRF": []} if method != "get" else {})}]
        for provider_path, operations in provider["paths"].items():
            browser_path = paths.browser + provider_path[len(paths.api) :]
            if browser_path in document["paths"]:
                continue
            for method, operation in operations.items():
                operation["security"] = [
                    {"BrowserSession": [], **({"BrowserCSRF": []} if method not in {"get", "head", "options"} else {})}
                ]
            document["paths"][browser_path] = operations
        return document

    return application


async def create_management_server(
    application: FastAPI,
    authority: LocalCertificateAuthority,
    *,
    host: str,
    port: int,
    install_signal_handlers: bool = True,
) -> Server:
    """Create an HTTPS-only Uvicorn server using the active provider leaf."""
    from auth_guide.cli.logging import ensure_uvicorn_access_policy

    ensure_uvicorn_access_policy()
    context = await authority.get_active_server_ssl_context()
    configuration = Config(
        application,
        host=host,
        port=port,
        ssl_context_factory=lambda _configuration, _default_factory: context,
        access_log=True,
        log_config=None,
    )
    server_type = Server if install_signal_handlers else _LifecycleManagedServer
    return server_type(configuration)


class _LifecycleManagedServer(Server):
    """Leave process signals to the provider lifecycle owner."""

    def install_signal_handlers(self) -> None:
        """Avoid replacing the server runtime's SIGTERM/SIGINT/SIGHUP handlers."""
