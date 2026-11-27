"""The core RAG architecture: retrieval and generation are separate functions.

STAGE A - RETRIEVAL (deterministic, no LLM)
    retrieve_context(): embeds the query, searches the student's own ChromaDB collection,
    filtered by doc_type, and returns the top-k chunks with their citation metadata.

STAGE B - GENERATION (constrained synthesis)
    generate_*(): builds a prompt that contains ONLY the retrieved chunks plus strict rules, and
    asks Gemini for a JSON object matching a Pydantic schema. The model never sees the vector store
    and is told to refuse when the context does not cover the request.

Every public generate_* function takes the retrieved blocks as an argument, so it is impossible
to call generation without first having run retrieval (or deliberately passing an empty list).
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from .config import settings
from .embeddings import get_embedder
from .llm import get_llm
from .models import (
    EvaluationOut,
    ExtractedQuestionsOut,
    GapReasonsOut,
    PlanNotesOut,
    QuizOut,
    TopicMapOut,
)
from . import vector_store

log = logging.getLogger("gapfinder.rag")

STUDY_MATERIAL_TYPES = ["notes"]  # what quizzes/explanations are grounded in

GROUNDING_RULES = """STRICT RULES:
1. Use ONLY the Context below. Do not use outside knowledge or the model's memory.
2. If the Context does not cover something, say the material does not cover it instead of inventing.
3. Every citation you output must be copied EXACTLY from one of the [Source: ...] labels in the Context.
4. Return valid JSON matching the requested schema and nothing else."""


# ===========================================================================
# STAGE A: RETRIEVAL
# ===========================================================================


async def retrieve_context(
    user_id: int,
    query_text: str,
    top_k: Optional[int] = None,
    doc_types: Optional[list[str]] = None,
    fallback_to_all: bool = True,
    subject: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Deterministic semantic search over the student's uploaded material. No generation here.

    `subject` narrows the search to that subject's documents (multi-subject accounts); if the subject
    has no matching chunks the search widens to all subjects, then to all non-past-paper documents.
    """
    top_k = top_k or settings.RETRIEVAL_TOP_K
    doc_types = doc_types or STUDY_MATERIAL_TYPES
    embedder = get_embedder()
    query_vec = await embedder.embed_query(query_text)

    base: dict[str, Any] = {"doc_type": {"$in": doc_types}}
    where: dict[str, Any] = {"$and": [base, {"subject": subject}]} if subject else base
    rows = vector_store.query(user_id, query_vec, top_k=top_k, where=where)
    if not rows and subject:
        rows = vector_store.query(user_id, query_vec, top_k=top_k, where=base)
    if not rows and fallback_to_all:
        # Student uploaded no study notes yet -> fall back to anything except past papers.
        rows = vector_store.query(user_id, query_vec, top_k=top_k, where={"doc_type": {"$ne": "past_paper"}})

    blocks = []
    for r in rows:
        blocks.append(
            {
                "content": r["content"],
                "citation": vector_store.citation_for(r["metadata"]),
                "metadata": r["metadata"],
                "similarity": r.get("similarity", 0.0),
            }
        )
    return blocks


def normalize_citation(citation: str) -> str:
    """'[Source: Notes.pdf, Page 3]' -> 'Notes.pdf, Page 3' (models sometimes echo the label wrapper)."""
    c = (citation or "").strip()
    c = re.sub(r"^\[?\s*source\s*:\s*", "", c, flags=re.I)
    return c.rstrip("]").strip()


def format_context(blocks: list[dict[str, Any]]) -> str:
    return "\n\n".join(f"[Source: {b['citation']}]\n{b['content']}" for b in blocks)


# ===========================================================================
# STAGE B: GENERATION (each function receives retrieved blocks; none retrieves)
# ===========================================================================


def build_quiz_prompt(topic_name: str, subtopics: list[str], blocks: list[dict[str, Any]], n: int) -> str:
    kinds = ", ".join("mcq" if i % 2 == 0 else "short" for i in range(n))
    sub = f" (subtopics: {', '.join(subtopics)})" if subtopics else ""
    return f"""You are a diagnostic exam generator for a student. Create exactly {n} questions on the topic "{topic_name}"{sub}.
Question types in this order: {kinds}.

{GROUNDING_RULES}
5. For "mcq": give exactly 4 options, only one correct, and set correct_answer to the full text of the correct option.
6. For "short": options must be an empty list and correct_answer is a 1-2 sentence model answer.
7. Questions must test understanding of the Context (why/how/apply), not trivia about formatting.
8. The explanation must state why the answer is right using the Context.

Context:
{format_context(blocks)}
"""


async def generate_quiz_questions(
    topic_name: str, subtopics: list[str], blocks: list[dict[str, Any]], n: int
) -> tuple[QuizOut, str]:
    prompt = build_quiz_prompt(topic_name, subtopics, blocks, n)
    out = await get_llm().generate_json(
        prompt, QuizOut, task="quiz", data={"topic": topic_name, "blocks": blocks, "n": n}, temperature=0.4
    )
    allowed = {b["citation"] for b in blocks}
    cleaned = []
    for q in out.questions[:n]:
        q.question_type = "mcq" if q.question_type.lower().startswith("m") else "short"
        q.citation = normalize_citation(q.citation)
        if q.citation not in allowed and blocks:
            # tolerate partial matches (e.g. the model dropped the page), else fall back to the top chunk
            match = next((c for c in allowed if q.citation and (q.citation in c or c in q.citation)), None)
            q.citation = match or blocks[0]["citation"]
        if q.question_type == "mcq":
            if len(q.options) < 2:
                continue
            if q.correct_answer not in q.options:
                # tolerate "B" / "b)" style answers
                letter = q.correct_answer.strip().rstrip(").:").upper()
                if len(letter) == 1 and "A" <= letter <= "Z" and ord(letter) - 65 < len(q.options):
                    q.correct_answer = q.options[ord(letter) - 65]
                else:
                    q.correct_answer = q.options[0]
        else:
            q.options = []
        cleaned.append(q)
    out.questions = cleaned
    return out, prompt


def build_evaluation_prompt(items: list[dict[str, Any]]) -> str:
    parts = []
    for it in items:
        opts = ("\nOptions: " + " | ".join(it["options"])) if it.get("options") else ""
        parts.append(
            f"""--- Question id {it['id']} ({it['question_type']}) ---
Question: {it['question']}{opts}
Correct answer: {it['correct_answer']}
Student answer: {it['student_answer'] or '(blank)'}
Source excerpt [Source: {it['citation']}]:
{it['source']}"""
        )
    body = "\n\n".join(parts)
    return f"""You are grading a student's diagnostic quiz. For each question decide whether the student's answer is correct and explain why it is right or wrong.

{GROUNDING_RULES}
5. For mcq, the answer is correct only if it is the same option as the correct answer.
6. For short answers, mark correct when the student conveys the key idea of the correct answer, even with different wording. Mark incorrect when the key idea is missing or wrong.
7. Feedback must be 2-3 sentences, name the specific concept involved, quote or paraphrase the source excerpt, and mention the source label.
8. Return one result per question id, in the same order.

{body}
"""


async def evaluate_answers(items: list[dict[str, Any]]) -> EvaluationOut:
    prompt = build_evaluation_prompt(items)
    return await get_llm().generate_json(prompt, EvaluationOut, task="evaluate", data={"items": items}, temperature=0.2)


def build_gap_reason_prompt(topics: list[dict[str, Any]]) -> str:
    parts = []
    for t in topics:
        wrong = "\n".join(
            f"  - Q: {w['question']}\n    Student: {w['student_answer'] or '(blank)'}\n    Correct: {w['correct_answer']} [Source: {w['citation']}]"
            for w in t["wrong"]
        )
        parts.append(f"Topic id {t['topic_id']}: {t['name']} - scored {t['correct']}/{t['total']}\nMissed questions:\n{wrong or '  (none)'}")
    return f"""You are a study doctor writing a diagnosis. For each topic, write ONE concise sentence that says how many questions were missed and names the specific sub-concepts the student got wrong, based only on the missed questions listed.
Example style: "Missed 3/4 questions on Thermodynamics, specifically failing to apply the First Law to adiabatic processes."

{GROUNDING_RULES}

{chr(10).join(parts)}
"""


async def generate_gap_reasons(topics: list[dict[str, Any]]) -> GapReasonsOut:
    if not topics:
        return GapReasonsOut(reasons=[])
    prompt = build_gap_reason_prompt(topics)
    return await get_llm().generate_json(prompt, GapReasonsOut, task="gap_reasons", data={"topics": topics}, temperature=0.3)


def build_plan_prompt(topics: list[dict[str, Any]], days: int, hours_per_day: float) -> str:
    parts = []
    for t in topics:
        secs = "; ".join(t["sections"]) or "(no sections found)"
        parts.append(
            f"Topic id {t['topic_id']}: {t['name']} - status {t['status']} ({t['accuracy_pct']}%), {t['minutes']} minutes allotted\n  Diagnosis: {t['reason']}\n  Relevant sections: {secs}"
        )
    return f"""You are building a revision plan for a student who has {days} day(s) with {hours_per_day} hour(s) per day. The time allocation per topic is already decided below. For EACH topic write:
- focus: 1-2 sentences saying exactly what to revise, referencing the relevant section citations given.
- tips: up to 3 short, concrete study actions for that topic.

{GROUNDING_RULES}
5. Mention only the sections listed for each topic. Do not invent chapter names.

{chr(10).join(parts)}
"""


async def generate_plan_notes(topics: list[dict[str, Any]], days: int, hours_per_day: float) -> PlanNotesOut:
    if not topics:
        return PlanNotesOut(notes=[])
    prompt = build_plan_prompt(topics, days, hours_per_day)
    return await get_llm().generate_json(prompt, PlanNotesOut, task="plan", data={"topics": topics}, temperature=0.4)


def build_chat_prompt(topic_name: str, question: str, blocks: list[dict[str, Any]], history: list[dict[str, str]]) -> str:
    hist = "\n".join(f"{m['role'].capitalize()}: {m['content']}" for m in history[-6:])
    return f"""You are an "Explain this topic" tutor. The student is studying "{topic_name}" and asks a question. Answer in plain language a student can understand, in at most 180 words.

{GROUNDING_RULES}
5. Cite the source after each key statement like this: [Source: <label>].
6. If the Context does not answer the question, reply exactly: "The uploaded material does not cover this. Try uploading the relevant chapter." and nothing else.
7. Return plain text, not JSON.

Context:
{format_context(blocks)}

Previous conversation:
{hist or '(none)'}

Student question: {question}
Answer:"""


async def answer_grounded(
    user_id: int, topic_name: str, question: str, history: list[dict[str, str]], subject: Optional[str] = None
) -> tuple[str, list[dict[str, Any]]]:
    """Stage A then Stage B, in that order, for the Explain-this-topic chat."""
    blocks = await retrieve_context(user_id, f"{topic_name}: {question}", top_k=5, subject=subject)
    if not blocks:
        return "The uploaded material does not cover this. Try uploading the relevant chapter.", []
    prompt = build_chat_prompt(topic_name, question, blocks, history)
    answer = await get_llm().generate_text(
        prompt, task="chat", data={"topic": topic_name, "question": question, "blocks": blocks}, temperature=0.3
    )
    return answer, blocks


# --- Topic-map helpers (Step 3). These read whole syllabus / past-paper text, not retrieved chunks,
#     because the syllabus itself is the source of truth for the topic list.


def build_topic_map_prompt(syllabus_text: str) -> str:
    return f"""Extract the hierarchical topic list from this syllabus. Return at most 15 top-level topics, each with its subtopics. Keep names short and exactly as the syllabus words them. Ignore administrative text (marks schemes, exam dates, instructions).

{GROUNDING_RULES}

Syllabus:
{syllabus_text}
"""


async def generate_topic_map(syllabus_text: str) -> TopicMapOut:
    prompt = build_topic_map_prompt(syllabus_text)
    return await get_llm().generate_json(prompt, TopicMapOut, task="topic_map", data={"syllabus_text": syllabus_text}, temperature=0.1)


def build_question_extraction_prompt(pages: list[dict[str, Any]]) -> str:
    body = "\n\n".join(f"=== Page {p['page']} ===\n{p['text']}" for p in pages)
    return f"""Extract every individual exam question from this past question paper. Split multi-part items into separate questions. Record the marks if printed and the page number the question appears on. Ignore instructions, headers and answer keys.

{GROUNDING_RULES}

Paper:
{body}
"""


async def extract_past_questions(pages: list[dict[str, Any]]) -> ExtractedQuestionsOut:
    prompt = build_question_extraction_prompt(pages)
    return await get_llm().generate_json(prompt, ExtractedQuestionsOut, task="extract_questions", data={"pages": pages}, temperature=0.1)


PIPELINE_DESCRIPTION = {
    "retrieval": {
        "where": "backend/rag_engine.py::retrieve_context, backend/vector_store.py",
        "how": "The topic name (or chat question) is embedded and used as a nearest-neighbour query against the student's own ChromaDB collection, filtered by doc_type. Only the top-k chunks and their metadata (filename, chapter, section, page) are returned. No language model is involved.",
    },
    "generation": {
        "where": "backend/rag_engine.py::generate_* functions, backend/llm.py",
        "how": "The retrieved chunks are pasted into a prompt under [Source: ...] labels with strict rules, and Gemini must answer with JSON matching a Pydantic schema. Citations are validated against the retrieved labels; anything else is replaced.",
    },
    "separation": "Generation functions take retrieved blocks as a parameter and never touch the vector store; retrieval never calls the model. The quiz trace endpoint shows both halves for any question.",
    "features": {
        "topic_map": "Syllabus text -> Gemini structured output; past-paper questions -> embedding similarity to topics (no LLM for the mapping step).",
        "quiz": "Per topic: retrieve top-4 study-material chunks -> generate 2 cited questions.",
        "evaluation": "Question + source chunk + student answer -> Gemini verdict and explanation (MCQ correctness is also checked deterministically).",
        "gap_report": "Deterministic thresholds (Weak <50%, Medium 50-79%, Strong >=80%) + Gemini-written reasons from the missed questions.",
        "plan": "Deterministic time allocation by priority=(1-accuracy)*(1+0.2*past_paper_frequency) -> Gemini writes per-topic focus notes citing sections.",
        "chat": "Same retrieve_context() call, then a constrained answer that must refuse when the material does not cover the question.",
    },
}
