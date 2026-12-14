from typing import Literal

from pydantic import BaseModel, Field


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    history: list[Message] = []


class ToolCall(BaseModel):
    name: str
    arguments: dict


class AskResponse(BaseModel):
    answer: str
    tool_calls: list[ToolCall]
