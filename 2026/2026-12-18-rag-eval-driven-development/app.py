import json
import time
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

import rag

ROOT = Path(__file__).parent
LOG_PATH = ROOT / "logs" / "events.jsonl"
LOG_PATH.parent.mkdir(exist_ok=True)

app = FastAPI()


# The channel lives in memory. The log file is only written, never read.

channel = []


def log_event(event):
    channel.append(event)

    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


# The bot

def bot_reply(question):
    thread_id = question["thread_id"]
    query = question["text"]

    search_results = rag.search(query)
    prompt = rag.build_prompt(query, search_results)
    answer = rag.llm(prompt, rag.instructions)

    event = {
        "id": uuid.uuid4().hex[:10],
        "ts": time.time(),
        "type": "message",
        "role": "bot",
        "text": answer,
        "thread_id": thread_id,
        "in_reply_to": question["id"],
        "search_results": search_results,
    }

    log_event(event)


# The API

class Message(BaseModel):
    role: str  # "student" or "teacher"
    text: str
    thread_id: str | None = None  # None: a new message in the channel


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/events")
def events():
    return channel


@app.post("/api/messages")
def post_message(message: Message, background: BackgroundTasks):
    is_reply = message.thread_id is not None

    message_id = uuid.uuid4().hex[:10]

    event = {
        "id": message_id,
        "ts": time.time(),
        "type": "message",
        "role": message.role,
        "text": message.text.strip(),
        "thread_id": message.thread_id if is_reply else message_id,
    }
    log_event(event)

    is_correction = (
        is_reply
        and message.role == "teacher"
        and "@bot" not in message.text.lower()
    )

    if not is_correction:
        background.add_task(bot_reply, event)

    return event
