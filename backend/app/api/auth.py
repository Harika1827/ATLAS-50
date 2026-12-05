"""Authentication endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.security import CurrentUser, create_access_token, get_current_user, verify_password
from app.database.models import User
from app.database.schemas import LoginRequest, TokenResponse, UserSummary
from app.database.session import get_db

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _authenticate(db: Session, username: str, password: str) -> TokenResponse:
    user = db.query(User).filter(User.username == username).first()
    if not user or not user.is_active or not verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    role_name = user.role.name if user.role else "viewer"
    token = create_access_token(username=user.username, role=role_name, user_id=user.id)
    return TokenResponse(
        access_token=token,
        user=UserSummary(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=role_name,
            is_active=user.is_active,
        ),
    )


@router.post("/login", response_model=TokenResponse)
def login_json(payload: LoginRequest, db: Session = Depends(get_db)):
    return _authenticate(db, payload.username, payload.password)


@router.post("/token", response_model=TokenResponse)
def login_form(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    return _authenticate(db, form_data.username, form_data.password)


@router.get("/me", response_model=UserSummary)
def get_me(current_user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == current_user.user_id).first()
    return UserSummary(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=current_user.role,
        is_active=user.is_active,
    )
