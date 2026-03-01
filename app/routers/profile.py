from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import User, UserApiKey
from ..schemas import ApiKeyUpdate, ApiKeyOut
from ..auth import get_current_user

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("/api-keys", response_model=ApiKeyOut)
def get_api_keys(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    keys = db.query(UserApiKey).filter(UserApiKey.user_id == current_user.id).first()
    if not keys:
        keys = UserApiKey(user_id=current_user.id)
        db.add(keys)
        db.commit()
        db.refresh(keys)

    masked = ApiKeyOut(
        id=keys.id,
        groww_api_key=_mask(keys.groww_api_key),
        groww_access_token=_mask(keys.groww_access_token),
        openai_api_key=_mask(keys.openai_api_key),
        gemini_api_key=_mask(keys.gemini_api_key),
        updated_at=keys.updated_at
    )
    return masked


@router.put("/api-keys", response_model=ApiKeyOut)
def update_api_keys(
    data: ApiKeyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    keys = db.query(UserApiKey).filter(UserApiKey.user_id == current_user.id).first()
    if not keys:
        keys = UserApiKey(user_id=current_user.id)
        db.add(keys)

    if data.groww_api_key is not None:
        keys.groww_api_key = data.groww_api_key
    if data.groww_access_token is not None:
        keys.groww_access_token = data.groww_access_token
    if data.openai_api_key is not None:
        keys.openai_api_key = data.openai_api_key
    if data.gemini_api_key is not None:
        keys.gemini_api_key = data.gemini_api_key

    db.commit()
    db.refresh(keys)

    return ApiKeyOut(
        id=keys.id,
        groww_api_key=_mask(keys.groww_api_key),
        groww_access_token=_mask(keys.groww_access_token),
        openai_api_key=_mask(keys.openai_api_key),
        gemini_api_key=_mask(keys.gemini_api_key),
        updated_at=keys.updated_at
    )


@router.get("/api-keys/status")
def check_api_key_status(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    keys = db.query(UserApiKey).filter(UserApiKey.user_id == current_user.id).first()
    return {
        "groww_configured": bool(keys and keys.groww_api_key),
        "groww_token_configured": bool(keys and keys.groww_access_token),
        "openai_configured": bool(keys and keys.openai_api_key),
        "gemini_configured": bool(keys and keys.gemini_api_key),
        "all_configured": bool(
            keys and keys.groww_api_key and keys.groww_access_token
            and keys.openai_api_key and keys.gemini_api_key
        )
    }


def _mask(value: str) -> str:
    if not value:
        return None
    if len(value) <= 8:
        return "****"
    return value[:4] + "****" + value[-4:]
