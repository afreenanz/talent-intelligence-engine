from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, DbSession, SettingsDep
from app.core.errors import PermissionDeniedError
from app.core.rate_limit import LOGIN, REGISTER, by_ip
from app.domains.auth import deletion, service
from app.domains.auth.schemas import (
    DeleteAccountRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(by_ip(REGISTER))],
)
def register(body: RegisterRequest, session: DbSession, settings: SettingsDep) -> UserOut:
    if not settings.signup_enabled:
        raise PermissionDeniedError(
            "New sign-ups are closed on this demo. Sign in with the demo account."
        )
    return UserOut.model_validate(service.register(session, body))


@router.post("/login", response_model=TokenPair, dependencies=[Depends(by_ip(LOGIN))])
def login(body: LoginRequest, session: DbSession, settings: SettingsDep) -> TokenPair:
    return service.login(session, body.email, body.password, settings)


@router.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshRequest, session: DbSession, settings: SettingsDep) -> TokenPair:
    return service.refresh(session, body.refresh_token, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, session: DbSession) -> None:
    service.logout(session, body.refresh_token)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    """The signed-in account (email, admin flag). The profile lives at /candidates/me."""
    return UserOut.model_validate(user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(by_ip(LOGIN))])
def delete_me(body: DeleteAccountRequest, user: CurrentUser, session: DbSession) -> None:
    """Permanently delete your account and all its data: profile, résumés (and their files),
    saved jobs, applications, activity, preferences and assistant conversations. Needs your
    password. Can't be undone."""
    deletion.delete_account(session, user, body.password)
