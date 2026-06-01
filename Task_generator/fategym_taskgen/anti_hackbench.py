"""Code-level anti-hackbench guards for FATEGym-owned synthetic tasks.

Tau2 benchmark data is only used as a reject corpus: generated rows may match
the public task/tool shape, but not instance-level task text, IDs, DB records,
or verifier targets.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from fategym_taskgen.native_contracts import load_native_tasks

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_TAU2_ORDER_ID_RE = re.compile(r"#W\d+")
_PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
_STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "this",
    "with",
    "from",
    "you",
    "your",
    "need",
    "want",
    "please",
    "help",
    "change",
    "update",
    "cancel",
    "return",
}


@dataclass(frozen=True)
class AntiHackbenchReport:
    ok: bool
    reasons: list[str] = field(default_factory=list)


@dataclass
class Tau2CorpusIndex:
    task_ids: set[str] = field(default_factory=set)
    db_ids: set[str] = field(default_factory=set)
    prompt_tokens: list[set[str]] = field(default_factory=list)
    verifier_tokens: list[set[str]] = field(default_factory=list)


def _tokens(text: str) -> set[str]:
    return {token for token in _TOKEN_RE.findall(text.lower()) if len(token) > 2 and token not in _STOPWORDS}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _task_prompt_text(task: dict[str, Any]) -> str:
    instructions = ((task.get("user_scenario") or {}).get("instructions") or {})
    return " ".join(
        str(instructions.get(key) or "")
        for key in ("reason_for_call", "known_info", "unknown_info", "task_instructions")
    )


def _verifier_text(task: dict[str, Any]) -> str:
    criteria = task.get("evaluation_criteria") or {}
    return json.dumps(
        {
            "env_assertions": criteria.get("env_assertions"),
            "communicate_info": criteria.get("communicate_info"),
            "nl_assertions": criteria.get("nl_assertions"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


@lru_cache(maxsize=1)
def build_tau2_corpus_index() -> Tau2CorpusIndex:
    index = Tau2CorpusIndex()
    for domain in ("retail", "airline", "telecom"):
        for task in load_native_tasks(domain):
            task_id = str(task.get("id") or "")
            if task_id:
                index.task_ids.add(task_id)
            blob = json.dumps(task, ensure_ascii=False, sort_keys=True)
            index.prompt_tokens.append(_tokens(_task_prompt_text(task)))
            index.verifier_tokens.append(_tokens(_verifier_text(task)))
            for match in _TAU2_ORDER_ID_RE.findall(blob):
                index.db_ids.add(match)
            for match in _PHONE_RE.findall(blob):
                index.db_ids.add(match)
            for key in ("reservation_id", "user_id", "customer_id", "line_id", "bill_id"):
                for match in re.findall(rf'"{key}"\s*:\s*"([^"]+)"', blob):
                    index.db_ids.add(match)
    return index


def check_task_against_tau2_corpus(
    task: dict[str, Any],
    *,
    prompt_similarity_threshold: float = 0.72,
    verifier_similarity_threshold: float = 0.86,
) -> AntiHackbenchReport:
    corpus = build_tau2_corpus_index()
    reasons: list[str] = []
    task_id = str(task.get("id") or "")
    if task_id in corpus.task_ids:
        reasons.append(f"tau2_task_id_collision:{task_id}")

    prompt_tokens = _tokens(_task_prompt_text(task))
    if prompt_tokens and corpus.prompt_tokens:
        best_prompt = max(_jaccard(prompt_tokens, ref) for ref in corpus.prompt_tokens)
        if best_prompt >= prompt_similarity_threshold:
            reasons.append(f"tau2_prompt_near_duplicate:{best_prompt:.3f}")

    verifier_tokens = _tokens(_verifier_text(task))
    if verifier_tokens and corpus.verifier_tokens:
        best_verifier = max(_jaccard(verifier_tokens, ref) for ref in corpus.verifier_tokens)
        if best_verifier >= verifier_similarity_threshold:
            reasons.append(f"tau2_verifier_near_duplicate:{best_verifier:.3f}")

    blob = json.dumps(task, ensure_ascii=False, sort_keys=True)
    for db_id in corpus.db_ids:
        if db_id and db_id in blob:
            reasons.append(f"tau2_db_id_reused:{db_id}")
            break

    return AntiHackbenchReport(ok=not reasons, reasons=reasons)
