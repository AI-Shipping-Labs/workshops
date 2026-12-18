
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()
openai_client = OpenAI()


import json
from pathlib import Path
from minsearch import Index

faq_path = Path("faq.json")
documents = json.loads(faq_path.read_text(encoding="utf-8"))

index = Index(
    text_fields=["question", "answer", "section"],
    keyword_fields=["id"],
)
index.fit(documents)


def search(query):
    return index.search(
        query,
        boost_dict={"question": 3, "answer": 1, "section": 0.5},
        num_results=5,
    )



prompt_template = """
<QUESTION>
{question}
</QUESTION>

<CONTEXT>
{context}
</CONTEXT>
""".strip()


def build_prompt(query, search_results):
    context = json.dumps(search_results, indent=2)
    return prompt_template.format(question=query, context=context)


instructions = """
You're a course assistant, your task is to answer the QUESTION from the
course students using the provided CONTEXT.

If the CONTEXT does not contain the answer, reply with exactly this sentence:
"I couldn't find this in the FAQ. An instructor will reply."
"""


def llm(user_prompt, instructions=None, model="gpt-4o-mini"):
    messages = []

    if instructions is not None:
        messages.append({
            "role": "system",
            "content": instructions
        })

    messages.append({
        "role": "user",
        "content": user_prompt
    })

    response = openai_client.responses.create(
        model=model,
        input=messages
    )

    return response.output_text


def llm(user_prompt, instructions=None, model="gpt-4o-mini"):
    messages = []

    if instructions is not None:
        messages.append({
            "role": "system",
            "content": instructions
        })

    messages.append({
        "role": "user",
        "content": user_prompt
    })

    response = openai_client.responses.create(
        model=model,
        input=messages
    )

    return response.output_text


def rag(query):
    search_results = search(query)
    prompt = build_prompt(query, search_results)
    answer = llm(prompt, instructions)
    return answer
