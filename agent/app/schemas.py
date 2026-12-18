from typing import Any, Optional

from pydantic import BaseModel


class AgentResumeRequest(BaseModel):
    run_id: str
    user_id: int
    conversation_id: Optional[int] = None
    decision: Any = None


class AgentChatRequest(BaseModel):
    run_id: Optional[str] = None
    user_id: int
    conversation_id: Optional[int] = None
    message: str
    scene: str = "other"
    mode: str = "auto"
    image_url: Optional[str] = None
    request_id: Optional[str] = None
    context: dict[str, Any] = {}
