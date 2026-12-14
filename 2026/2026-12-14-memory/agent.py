import json
import os
from datetime import date

from openai import AsyncOpenAI

from renderer import BaseRenderer
from tools import MEMORY, TOOLS, call_tool

MODEL_NAME = os.getenv("MODEL_NAME", "gpt-6-luna")
MAX_ITERATIONS = int(os.getenv("MAX_ITERATIONS", "15"))


GENERAL_INSTRUCTIONS = """
You're a helpful assistant

Search before answering questions about facts you're not sure of.
When you use web results, list the URLs you relied on under "Sources".
Keep answers concise.

""".strip()

INSTRUCTIONS_TEMPLATE = """
{GENERAL_INSTRUCTIONS}

{MEMORY_INSTRUCTIONS}

Today's date is {today}
"""


def system_prompt() -> str:
    # Filled on every run, not once at import: the memory index changes when
    # the agent saves something, and the date changes while the server runs.
    return INSTRUCTIONS_TEMPLATE.format(
        GENERAL_INSTRUCTIONS=GENERAL_INSTRUCTIONS,
        MEMORY_INSTRUCTIONS=MEMORY.instructions(),
        today=date.today().strftime("%A, %Y-%m-%d"),
    )



async def request_response(client: AsyncOpenAI, message_history, renderer: BaseRenderer):
    async with client.responses.stream(
        model=MODEL_NAME,
        input=message_history,
        tools=TOOLS,
    ) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                await renderer.handle_event("token", {"delta": event.delta})

        return await stream.get_final_response()


def append_tool_messages(message_history, item, result):
    message_history.append({
        "type": "function_call",
        "call_id": item.call_id,
        "name": item.name,
        "arguments": item.arguments,
    })
    message_history.append({
        "type": "function_call_output",
        "call_id": item.call_id,
        "output": json.dumps(result),
    })


async def handle_tool_calls(response, message_history, renderer: BaseRenderer):
    has_tool_calls = False

    for item in response.output:
        if item.type != "function_call":
            continue

        has_tool_calls = True

        args = json.loads(item.arguments)
        await renderer.handle_event(
            "tool_call",
            {"name": item.name, "arguments": args},
        )

        result = await call_tool(item.name, args)
        await renderer.handle_event(
            "tool_result",
            {"name": item.name, "result": result},
        )

        append_tool_messages(message_history, item, result)

    return has_tool_calls


def collect_answer(response) -> str:
    answer = ""
    for item in response.output:
        if item.type != "message":
            continue
        for content in item.content:
            if getattr(content, "text", None):
                answer += content.text
    return answer


async def run_agent(
    client: AsyncOpenAI,
    question: str,
    renderer: BaseRenderer,
    history: list[dict] | None = None,
) -> str:
    await renderer.handle_event("status", {"message": "thinking..."})
    message_history = [
        # rebuilt every run so the prompt has today's date and the latest memory index
        {"role": "system", "content": system_prompt()},
        *(history or []),
        {"role": "user", "content": question},
    ]

    final_answer = "(stopped: reached max iterations)"
    for iteration in range(1, MAX_ITERATIONS + 1):
        await renderer.handle_event("iteration", {"n": iteration})

        response = await request_response(client, message_history, renderer)
        has_tool_calls = await handle_tool_calls(response, message_history, renderer)

        if not has_tool_calls:
            final_answer = collect_answer(response)
            break

    await renderer.handle_event("done", {"answer": final_answer})
    return final_answer
