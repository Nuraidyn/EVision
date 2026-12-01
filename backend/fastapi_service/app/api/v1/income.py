from fastapi import APIRouter, HTTPException

from app.schemas import IncomeChatRequest, IncomeChatResponse
from app.services.income_insights import generate_income_chat

router = APIRouter(tags=["income"])


@router.post("/income/chat", response_model=IncomeChatResponse)
def income_chat(payload: IncomeChatRequest):
    """
    Conversational financial advisor chat grounded in the user's income profile.

    Public endpoint — stateless, no conversation persistence. The full message
    history is sent by the client each request. The financial profile is used
    as system context so answers reference the user's specific numbers.
    Always returns HTTP 200 with a ``provider`` field (llm name or "fallback").
    """
    try:
        return generate_income_chat(payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
