"""Offline stand-in for Gemini (LLM_PROVIDER=mock).

Used for local development and automated tests when no API key is available. It produces
deterministic, schema-valid output derived purely from the retrieved context it is given, so the
whole upload -> quiz -> gap report -> plan loop can be exercised without network access.
It is NOT used in deployment.
"""
from __future__ import annotations

import random
import re
from typing import Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "was", "were", "for", "on", "with",
    "as", "by", "that", "this", "it", "its", "be", "from", "at", "which", "into", "than", "then",
    "also", "can", "has", "have", "had", "not", "but", "their", "they", "these", "those", "such",
}

_HEADING_RE = re.compile(r"^\s*(?:(?:unit|chapter|module|part|section)\s+[\dIVX]+[\.:)]?\s*|\d+(?:\.\d+)*[\.)]?\s+)(.+)$", re.I)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    return [p.strip() for p in parts if len(p.strip()) > 25]


def _keywords(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text)
    seen: list[str] = []
    for w in words:
        lw = w.lower()
        if lw in _STOP or lw in seen:
            continue
        seen.append(lw)
    return seen


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


class MockLLM:
    name = "mock"
    model = "mock-offline"
    last_used = "mock-offline"

    def status(self) -> dict:
        return {"provider": "mock", "primary": self.model, "chain": [self.model], "cooldown": {}}

    async def generate_json(
        self, prompt: str, schema: Type[T], *, task: str = "", data: Optional[dict] = None, temperature: float = 0.3
    ) -> T:
        data = data or {}
        handler = getattr(self, f"_task_{task}", None)
        if handler is None:
            raise ValueError(f"MockLLM has no handler for task '{task}'")
        return schema.model_validate(handler(data))

    async def generate_text(self, prompt: str, *, task: str = "", data: Optional[dict] = None, temperature: float = 0.3) -> str:
        data = data or {}
        if task == "chat":
            return self._task_chat(data)
        return "Mock response."

    # ---- task handlers -------------------------------------------------------------------

    def _task_topic_map(self, data: dict) -> dict:
        text = data.get("syllabus_text", "")
        topics: list[dict] = []
        current: Optional[dict] = None
        for raw in text.splitlines():
            line = raw.strip(" \t-•*")
            if not line:
                continue
            m = _HEADING_RE.match(raw.strip())
            is_top = bool(m) and not raw.startswith((" ", "\t")) and not re.match(r"^\d+\.\d+", raw.strip())
            if is_top:
                current = {"name": m.group(1).strip().rstrip(":"), "description": "", "subtopics": []}
                topics.append(current)
            elif current is not None and len(line) < 120:
                sub = re.sub(r"^\d+(\.\d+)*[\.)]?\s*", "", line)
                if sub and sub.lower() not in {s.lower() for s in current["subtopics"]}:
                    current["subtopics"].append(sub)
        if not topics:
            for line in text.splitlines():
                line = line.strip(" \t-•*")
                if 3 < len(line) < 80:
                    topics.append({"name": line, "description": "", "subtopics": []})
                if len(topics) >= 8:
                    break
        for t in topics:
            t["description"] = f"Covers {', '.join(t['subtopics'][:3]) or t['name'].lower()}."
        return {"topics": topics[:15]}

    def _task_extract_questions(self, data: dict) -> dict:
        out = []
        for page in data.get("pages", []):
            for line in page.get("text", "").splitlines():
                s = line.strip()
                if len(s) < 12:
                    continue
                if s.endswith("?") or re.match(r"^(q\.?\s*)?\d+[\.)]\s+", s, re.I):
                    marks = 0
                    mm = re.search(r"[\[(](\d+)\s*marks?[\])]", s, re.I)
                    if mm:
                        marks = int(mm.group(1))
                    q = re.sub(r"^(q\.?\s*)?\d+[\.)]\s+", "", s, flags=re.I)
                    q = re.sub(r"\s*[\[(]\d+\s*marks?[\])]\s*$", "", q, flags=re.I)
                    out.append({"text": q, "marks": marks, "page": page.get("page", 1)})
        return {"questions": out[:60]}

    def _task_quiz(self, data: dict) -> dict:
        topic = data.get("topic", "the topic")
        blocks = data.get("blocks", [])
        n = int(data.get("n", 2))
        rng = random.Random(hash(topic) & 0xFFFF)
        questions = []
        for i in range(n):
            block = blocks[i % len(blocks)] if blocks else {"content": f"{topic} is important.", "citation": "unknown"}
            sents = _sentences(block["content"]) or [block["content"]]
            sent = sents[i % len(sents)]
            kws = _keywords(sent)
            if i % 2 == 0 and kws:
                answer = kws[len(kws) // 2]
                pool = [k for k in _keywords(block["content"]) if k != answer]
                rng.shuffle(pool)
                distractors = (pool + ["energy", "process", "system"])[:3]
                options = [answer] + distractors
                rng.shuffle(options)
                stem = re.sub(re.escape(answer), "_____", sent, count=1, flags=re.I)
                questions.append(
                    {
                        "question_type": "mcq",
                        "question": f"Fill in the blank ({topic}): {stem}",
                        "options": [o.capitalize() for o in options],
                        "correct_answer": answer.capitalize(),
                        "explanation": f"The source states: \"{sent}\"",
                        "citation": block["citation"],
                    }
                )
            else:
                questions.append(
                    {
                        "question_type": "short",
                        "question": f"In one or two sentences, explain this point about {topic}: \"{sent[:90]}...\"",
                        "options": [],
                        "correct_answer": sent,
                        "explanation": f"A good answer restates the idea in the source: \"{sent}\"",
                        "citation": block["citation"],
                    }
                )
        return {"questions": questions}

    def _task_evaluate(self, data: dict) -> dict:
        results = []
        for item in data.get("items", []):
            student = _norm(item.get("student_answer", ""))
            correct = _norm(item.get("correct_answer", ""))
            if item.get("question_type") == "mcq":
                ok = student == correct
            else:
                kws = set(_keywords(correct))
                hit = len(kws & set(_keywords(student)))
                ok = bool(kws) and hit / max(1, len(kws)) >= 0.35
            if ok:
                fb = f"Correct. Your answer matches the source material ({item.get('citation')})."
            else:
                fb = (
                    f"Not quite. The source ({item.get('citation')}) says: \"{item.get('correct_answer')}\". "
                    f"Your answer \"{item.get('student_answer') or '(blank)'}\" misses that point."
                )
            results.append({"question_id": item["id"], "is_correct": ok, "feedback": fb})
        return {"results": results}

    def _task_gap_reasons(self, data: dict) -> dict:
        reasons = []
        for t in data.get("topics", []):
            wrong = t.get("wrong", [])
            missed = "; ".join(w["question"][:70].rstrip(".?") + "?" for w in wrong[:2])
            reasons.append(
                {
                    "topic_id": t["topic_id"],
                    "reason": f"Missed {t['total'] - t['correct']}/{t['total']} questions on {t['name']}"
                    + (f", specifically: {missed}" if missed else "."),
                }
            )
        return {"reasons": reasons}

    def _task_plan(self, data: dict) -> dict:
        notes = []
        for t in data.get("topics", []):
            secs = ", ".join(t.get("sections", [])[:2]) or "your notes"
            notes.append(
                {
                    "topic_id": t["topic_id"],
                    "focus": f"Re-read {secs} and rework the questions you missed on {t['name']}.",
                    "tips": ["Summarise the section in your own words", "Redo the missed questions without notes"],
                }
            )
        return {"notes": notes}

    def _task_chat(self, data: dict) -> str:
        blocks = data.get("blocks", [])
        if not blocks:
            return "The uploaded material does not cover this question."
        q_kws = set(_keywords(data.get("question", "")))
        best = max(blocks, key=lambda b: len(q_kws & set(_keywords(b["content"]))))
        sents = _sentences(best["content"])[:3]
        return " ".join(sents) + f" [Source: {best['citation']}]"
