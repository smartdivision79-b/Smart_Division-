"""Authentication endpoints: register, login, and current user."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.i18n import SUPPORTED_LANGUAGES
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.db.session import get_session
from app.models.enums import UserStatus
from app.models.user import User
from app.schemas.auth import (
    LanguageOptionRead,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileUpdate,
    UserRead,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_read(user: User) -> UserRead:
    return UserRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        preferred_language=user.preferred_language,
        status=user.status,
        created_at=user.created_at,
    )


@router.get("/languages", response_model=list[LanguageOptionRead])
def list_supported_languages() -> list[LanguageOptionRead]:
    """List all supported platform languages in native scripts and text directions."""
    return [
        LanguageOptionRead(
            code=spec.code,
            english_name=spec.english_name,
            native_name=spec.native_name,
            dir=spec.dir,
        )
        for spec in SUPPORTED_LANGUAGES.values()
    ]


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterRequest,
    session: Session = Depends(get_session),
) -> TokenResponse:
    """Register a new user account with salted PBKDF2 password hashing."""
    existing = session.exec(select(User).where(User.email == payload.email)).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        preferred_language=payload.preferred_language,
        status=UserStatus.ACTIVE,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    session.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=_to_user_read(user))


@router.post("/login", response_model=TokenResponse)
def login_user(
    payload: LoginRequest,
    session: Session = Depends(get_session),
) -> TokenResponse:
    """Authenticate user credentials and issue a signed bearer token."""
    user = session.exec(select(User).where(User.email == payload.email)).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This user account is disabled.",
        )

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=_to_user_read(user))


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserRead:
    """Return the authenticated user's profile."""
    return _to_user_read(current_user)


@router.patch("/me", response_model=UserRead)
def update_current_user_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> UserRead:
    """Update the authenticated user's preferred language and/or display name."""
    if payload.preferred_language is not None:
        current_user.preferred_language = payload.preferred_language
    if payload.display_name is not None:
        current_user.display_name = payload.display_name
    session.add(current_user)
    session.commit()
    session.refresh(current_user)
    return _to_user_read(current_user)
