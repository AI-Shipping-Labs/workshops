import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from openai import AsyncOpenAI  # noqa: E402

from agent import run_agent, system_prompt  # noqa: E402
from renderer import CollectingRenderer, SSEQueueRenderer  # noqa: E402
from schemas import AskRequest, AskResponse, ToolCall  # noqa: E402
from tools import MEMORY  # noqa: E402

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.openai_client = AsyncOpenAI()
    yield


app = FastAPI(title="Web Agent", lifespan=lifespan)


def history_of(req: AskRequest) -> list[dict]:
    return [m.model_dump() for m in req.history]


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/instructions")
async def instructions():
    """The prompts exactly as the next request will see them."""
    return {
        "agent": system_prompt(),
    }


@app.get("/memories")
async def list_memories():
    return {
        "memories": MEMORY.all(),
        "location": str(getattr(MEMORY, "root", "")),
    }


@app.delete("/memories/{name}")
async def delete_memory(name: str):
    try:
        result = MEMORY.delete(name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if "error" in result:
        raise HTTPException(404, result["error"])
    return result


@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    renderer = CollectingRenderer()
    await run_agent(app.state.openai_client, req.question, renderer, history_of(req))
    return AskResponse(
        answer=renderer.answer,
        tool_calls=[ToolCall(**tc) for tc in renderer.tool_calls],
    )


@app.post("/ask/stream")
async def ask_stream(req: AskRequest):
    queue: asyncio.Queue = asyncio.Queue()
    renderer = SSEQueueRenderer(queue)

    async def producer():
        try:
            await run_agent(app.state.openai_client, req.question, renderer, history_of(req))
        except Exception as e:
            await renderer.handle_event("error", {"message": f"{type(e).__name__}: {e}"})
        finally:
            await queue.put(None)

    async def event_generator():
        task = asyncio.create_task(producer())
        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk
        finally:
            await task

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


class FrontendFiles(StaticFiles):
    """Static files with cache headers that keep open tabs from running stale JS.

    Vite fingerprints everything under assets/ (index-<hash>.js), so those can be
    cached forever. index.html and anything else unhashed must be revalidated on
    every load, otherwise a browser keeps an old page pointing at old JS.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            if path.startswith("assets/"):
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                response.headers["Cache-Control"] = "no-cache"
        return response


if STATIC_DIR.is_dir():
    app.mount("/", FrontendFiles(directory=STATIC_DIR, html=True), name="static")
