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
_TOOL_CLAUDE = "Claude"
_TOOL_CODEX = "Codex / ChatGPT"
_TOOL_GEMINI = "Gemini / Antigravity"
_TOOL_LM_STUDIO = "LM Studio"
_TOOL_PYTORCH = "PyTorch / ML"
_TOOL_TOKENS: tuple[tuple[str, str], ...] = (
    (".claude", _TOOL_CLAUDE), ("claude", _TOOL_CLAUDE), ("claudefordesktop", _TOOL_CLAUDE),
    (".codex", _TOOL_CODEX), ("codex", _TOOL_CODEX), ("openai.chatgpt", _TOOL_CODEX),
    ("com.openai.chat", _TOOL_CODEX), ("openai", _TOOL_CODEX),
    ("antigravity", _TOOL_GEMINI), (".gemini", _TOOL_GEMINI), ("gemini", _TOOL_GEMINI),
    (".cursor", "Cursor"), ("cursor", "Cursor"),
    ("windsurf", "Windsurf"), (".codeium", "Windsurf"),
    (".copilot", "GitHub Copilot"), (".continue", "Continue"),
    ("opencode", "OpenCode"), (".aider", "Aider"), ("aider", "Aider"), ("goose", "Goose"),
    ("kiro", "Kiro"), ("trae", "Trae"), ("cherrystudio", "CherryStudio"), ("jan", "Jan"),
    (".lmstudio", _TOOL_LM_STUDIO), ("lm studio", _TOOL_LM_STUDIO),
    ("lm-studio", _TOOL_LM_STUDIO), ("lmstudio", _TOOL_LM_STUDIO),
    (".ollama", "Ollama"), ("ollama", "Ollama"), ("comfyui", "ComfyUI"),
    ("huggingface", "Hugging Face"), ("ms-playwright", "Playwright"),
    ("torch", _TOOL_PYTORCH), ("triton", _TOOL_PYTORCH), ("vllm", _TOOL_PYTORCH),
    ("whisper", _TOOL_PYTORCH), ("tiktoken", _TOOL_PYTORCH), ("anthropic", _TOOL_CLAUDE),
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


@dataclass(frozen=True, slots=True)
class _AiSurveyContext:
    matcher: _Matcher
    coverage: object
    blocked: set[Node]
    omitted: set[Node]
    partial: bool
    temp_enabled: bool
    wt_enabled: bool
    temp_cutoff: float
    wt_cutoff: float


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
    context = _build_ai_context(root, policy, partial, now, cancel)
    if context is None:
        return None
    found: list[AiEntry] = []
    stack = _initial_ai_stack(root)
    while stack:
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        folder, parts = stack.pop()
        _visit_ai_folder(folder, parts, context, found, stack)
    return _summarize_ai(found)


def _build_ai_context(root: Node, policy: CleanupPolicy | None, partial: bool,
                      now: float | None, cancel: threading.Event | None) -> _AiSurveyContext | None:
    coverage = coverage_of(root, cancel=cancel)
    if coverage is None:
        return None
    blocked, omitted = _policy_boundaries(root, policy, cancel)
    if cancel is not None and cancel.is_set():
        return None
    now_value = time.time() if now is None else now
    temp_rule = next(rule for rule in RULES if rule.key == "ai_temp")
    matcher = _Matcher((replace(temp_rule, details=replace(temp_rule.details, minimum_age=0)), _MODEL_RULE), now_value)
    temp_enabled, temp_cutoff = _rule_gate(policy, "ai_temp", now_value)
    wt_enabled, wt_cutoff = _rule_gate(policy, STALE_WORKTREES, now_value)
    return _AiSurveyContext(matcher, coverage, blocked, omitted, partial,
                            temp_enabled, wt_enabled, temp_cutoff, wt_cutoff)


def _rule_gate(policy: CleanupPolicy | None, key: str, now_value: float) -> tuple[bool, float]:
    setting = policy.setting(key) if policy is not None else None
    enabled = True if setting is None else setting.enabled
    days = DETAILS[key].minimum_age if setting is None else setting.minimum_age
    return enabled, now_value - days * _DAY


def _initial_ai_stack(root: Node) -> list[tuple[Node, tuple[str, ...]]]:
    if root.path is not None:
        return [(root, _parts(root.path))]
    return [(child, _parts(child.path)) for child in root.children
            if child.is_dir and not child.is_link and child.error is None]


def _visit_ai_folder(folder: Node, parts: tuple[str, ...], context: _AiSurveyContext,
                     found: list[AiEntry], stack: list[tuple[Node, tuple[str, ...]]]) -> None:
    for child in folder.children:
        if not child.is_dir or child.is_link or child.error is not None:
            continue
        leaf = child.name.casefold()
        child_parts = (*parts, leaf)
        entry = _classify_ai_dir(child, parts, leaf, child_parts, context)
        if entry is not None:
            found.append(entry)
        elif child.children:
            stack.append((child, child_parts))


def _classify_ai_dir(child: Node, parts: tuple[str, ...], leaf: str,
                     child_parts: tuple[str, ...], context: _AiSurveyContext) -> AiEntry | None:
    can_clean = (not context.partial and child not in context.blocked
                 and child not in context.omitted and context.coverage.can_clean(child))
    key = context.matcher.folder_key_lazy(parts, leaf, set, child, ignore_age=True)
    if key == "ai_temp":
        reviewable = context.temp_enabled and can_clean and 0 < child.modified <= context.temp_cutoff
        return AiEntry(child, ai_tool_name(child_parts), TEMP_KIND, reviewable, can_clean)
    if key == MODEL_KIND:
        return AiEntry(child, ai_tool_name(child_parts), MODEL_KIND, False, can_clean)
    if _is_ai_worktree(child, child_parts):
        reviewable = context.wt_enabled and can_clean and 0 < child.modified <= context.wt_cutoff
        return AiEntry(child, ai_tool_name(child_parts), WORKTREE_KIND, reviewable, can_clean)
    return None


def _summarize_ai(found: list[AiEntry]) -> AiSummary:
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
