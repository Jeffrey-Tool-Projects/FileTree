"""Recorded inventory of AI tool temp folders, caches, model stores and AI worktrees (zero disk I/O)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace

from je_file_tree.core.cleanup import (
    DETAILS,
    RULES,
    STALE_WORKTREES,
    Rule,
    RuleDetails,
    _is_git_worktree,
    _Matcher,
    _parts,
    _policy_boundaries,
)
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

TEMP_KIND, MODEL_KIND, WORKTREE_KIND = "temp", "model", "worktree"
_ROW_LIMIT = 1000
_DAY = 86400.0
_SUBSTRING_TOKEN_MIN = 4
_AI_WORKTREE_HOSTS = frozenset({".claude", ".codex", ".cursor"})
_MODEL_RULE = Rule(
    MODEL_KIND,
    folders=(".ollama/models", ".cache/huggingface/hub", ".lmstudio/models", "ComfyUI/models"),
    details=RuleDetails("application_state", 0, "manual", MODEL_KIND, MODEL_KIND),
)
_TOOL_TOKENS: tuple[tuple[str, str], ...] = (
    (".claude", "Claude"), ("claude", "Claude"), ("claudefordesktop", "Claude"),
    (".codex", "Codex / ChatGPT"), ("codex", "Codex / ChatGPT"), ("openai.chatgpt", "Codex / ChatGPT"),
    ("com.openai.chat", "Codex / ChatGPT"), ("openai", "Codex / ChatGPT"),
    ("antigravity", "Gemini / Antigravity"), (".gemini", "Gemini / Antigravity"), ("gemini", "Gemini / Antigravity"),
    (".cursor", "Cursor"), ("cursor", "Cursor"),
    ("windsurf", "Windsurf"), (".codeium", "Windsurf"),
    (".copilot", "GitHub Copilot"), (".continue", "Continue"),
    ("opencode", "OpenCode"), (".aider", "Aider"), ("aider", "Aider"), ("goose", "Goose"),
    ("kiro", "Kiro"), ("trae", "Trae"), ("cherrystudio", "CherryStudio"), ("jan", "Jan"),
    (".lmstudio", "LM Studio"), ("lm studio", "LM Studio"), ("lm-studio", "LM Studio"), ("lmstudio", "LM Studio"),
    (".ollama", "Ollama"), ("ollama", "Ollama"), ("comfyui", "ComfyUI"),
    ("huggingface", "Hugging Face"), ("ms-playwright", "Playwright"),
    ("torch", "PyTorch / ML"), ("triton", "PyTorch / ML"), ("vllm", "PyTorch / ML"),
    ("whisper", "PyTorch / ML"), ("tiktoken", "PyTorch / ML"), ("anthropic", "Claude"),
)


@dataclass(frozen=True, slots=True)
class AiEntry:
    """One AI-related folder found in the scan (temp/cache, local model store or AI worktree)."""

    node: Node
    tool: str
    kind: str
    reviewable: bool
    complete: bool


@dataclass(frozen=True, slots=True)
class AiSummary:
    """Bounded AI entries largest first, with complete totals and reviewable subset."""

    rows: list[AiEntry]
    count: int
    total_size: int
    reviewable_count: int
    reviewable_size: int


def ai_tool_name(parts: tuple[str, ...]) -> str:
    """Identify the AI tool owning a casefolded path tuple."""
    for segment in reversed(parts):
        for token, label in _TOOL_TOKENS:
            if segment == token or (len(token) >= _SUBSTRING_TOKEN_MIN and token in segment):
                return label
    return "AI"


def ai_usage(root: Node, *, policy: CleanupPolicy | None = None, partial: bool = False,
             now: float | None = None, cancel: threading.Event | None = None) -> AiSummary | None:
    """Survey AI temp/caches, model stores and AI worktrees from recorded nodes only; None if cancelled."""
    coverage = coverage_of(root, cancel=cancel)
    if coverage is None:
        return None
    blocked, omitted = _policy_boundaries(root, policy, cancel)
    if cancel is not None and cancel.is_set():
        return None
    now_value = time.time() if now is None else now
    temp_rule = next(rule for rule in RULES if rule.key == "ai_temp")
    matcher = _Matcher((replace(temp_rule, details=replace(temp_rule.details, minimum_age=0)), _MODEL_RULE), now_value)
    temp_setting = policy.setting("ai_temp") if policy is not None else None
    wt_setting = policy.setting(STALE_WORKTREES) if policy is not None else None
    temp_enabled = True if temp_setting is None else temp_setting.enabled
    wt_enabled = True if wt_setting is None else wt_setting.enabled
    temp_days = DETAILS["ai_temp"].minimum_age if temp_setting is None else temp_setting.minimum_age
    wt_days = DETAILS[STALE_WORKTREES].minimum_age if wt_setting is None else wt_setting.minimum_age
    temp_cutoff, wt_cutoff = now_value - temp_days * _DAY, now_value - wt_days * _DAY
    found: list[AiEntry] = []
    stack: list[tuple[Node, tuple[str, ...]]] = (
        [(child, _parts(child.path)) for child in root.children
         if child.is_dir and not child.is_link and child.error is None]
        if root.path is None else [(root, _parts(root.path))]
    )
    while stack:
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        folder, parts = stack.pop()
        for child in folder.children:
            if not child.is_dir or child.is_link or child.error is not None:
                continue
            leaf = child.name.casefold()
            child_parts = (*parts, leaf)
            can_clean = not partial and child not in blocked and child not in omitted and coverage.can_clean(child)
            key = matcher.folder_key_lazy(parts, leaf, set, child, ignore_age=True)
            if key == "ai_temp":
                reviewable = temp_enabled and can_clean and 0 < child.modified <= temp_cutoff
                found.append(AiEntry(child, ai_tool_name(child_parts), TEMP_KIND, reviewable, can_clean))
                continue
            if key == MODEL_KIND:
                found.append(AiEntry(child, ai_tool_name(child_parts), MODEL_KIND, False, can_clean))
                continue
            if _is_ai_worktree(child, child_parts):
                reviewable = wt_enabled and can_clean and 0 < child.modified <= wt_cutoff
                found.append(AiEntry(child, ai_tool_name(child_parts), WORKTREE_KIND, reviewable, can_clean))
                continue
            if child.children:
                stack.append((child, child_parts))
    found.sort(key=lambda entry: (-entry.node.size, entry.tool, entry.node.name.casefold()))
    reviewable_rows = [entry for entry in found if entry.reviewable]
    return AiSummary(
        found[:_ROW_LIMIT],
        len(found),
        sum(entry.node.size for entry in found),
        len(reviewable_rows),
        sum(entry.node.size for entry in reviewable_rows),
    )


def _is_ai_worktree(folder: Node, parts: tuple[str, ...]) -> bool:
    if not any(part in _AI_WORKTREE_HOSTS for part in parts[-4:-1]):
        return False
    git_file = next((child for child in folder.children if not child.is_dir and not child.is_link
                     and child.error is None and child.name.casefold() == ".git"), None)
    return git_file is not None and _is_git_worktree(folder, parts, git_file)
