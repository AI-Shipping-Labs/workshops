from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_QUESTION_CHARS = 2000


class AskRequest(BaseModel):
    """The conversation lives on the server (sessions.py); clients send only an id."""
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    session_id: str | None = Field(default=None, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def reject_history(cls, data):
        if isinstance(data, dict) and "history" in data:
            raise ValueError("`history` is not accepted: the server keeps the conversation. "
                             "Send `session_id` from the previous response instead.")
        return data


class ToolCall(BaseModel):
    name: str
    arguments: dict


class Action(BaseModel):
    """A refund proposal or refusal, built in code from the tool result."""
    type: Literal["refund_proposal", "refund_refused"]
    order_id: str = ""
    proposal_id: str | None = None
    amount: float | None = None
    currency: str | None = None
    reason: str | None = None
    status: str | None = None
    expires_at: str | None = None
    error: str | None = None


class Removal(BaseModel):
    """Something the output filter took out of the answer. The removed text itself is not sent."""
    rule: str
    reason: str


class AskResponse(BaseModel):
    answer: str
    session_id: str
    tool_calls: list[ToolCall]
    actions: list[Action] = Field(default_factory=list)
    removals: list[Removal] = Field(default_factory=list)
