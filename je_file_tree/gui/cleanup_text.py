"""Translate the evidence, risk and rebuild instructions attached to clean-up rules."""

from je_file_tree.core.app_storage import application_hint
from je_file_tree.core.cleanup import CUSTOM_PREFIX, DETAILS, RuleDetails
from je_file_tree.core.formatting import format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.gui.i18n import tr


_CUSTOM = RuleDetails("custom", 0, "manual", "custom", "custom")


def title(key: str) -> str:
    """The name of a clean-up group; rules the user wrote carry their own."""
    if key.startswith(CUSTOM_PREFIX):
        return tr("cleanup_custom", name=key.removeprefix(CUSTOM_PREFIX))
    return tr(f"cleanup_{key}")


def explanation(key: str, details: RuleDetails | None = None) -> str:
    """Full rule explanation for group tooltips and the review queue."""
    custom = key.startswith(CUSTOM_PREFIX)
    details = details or (_CUSTOM if custom else DETAILS[key])
    return tr("cleanup_evidence", category=tr(f"cleanup_category_{details.category}"),
              days=str(details.minimum_age), risk=tr(f"cleanup_risk_{details.level}"),
              evidence=tr("cleanup_custom_tip" if custom else f"cleanup_{key}_tip"),
              rebuild=tr(f"cleanup_rebuild_{details.rebuild}"))


def source_information(node: Node, key: str) -> str:
    """Display the same source hint as the application report and only captured access times."""
    app = application_hint(node, key) or tr("size_unknown")
    access = format_time(node.accessed or 0) or tr("size_unknown")
    return f"{tr('clean_app')}  {app}\n{tr('column_accessed')}  {access}"


def candidate_details(node: Node, key: str, details: RuleDetails, unit: str) -> str:
    """Describe the selected entry. Allocation is not a promise of immediately freed space."""
    modified = format_time(node.modified) or tr("size_unknown")
    return "\n".join((f"{title(key)} · {tr(f'cleanup_risk_{details.level}')}", node.path or node.name,
                      source_information(node, key), f"{tr('column_modified')}  {modified}",
                      f"{tr('overview_allocated')}  {format_size(node.allocated, unit)}", explanation(key, details),
                      tr("cleanup_risk_protected" if details.level == "protected" else "clean_estimate")))
