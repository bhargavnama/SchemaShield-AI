"""Compare fixture-level diagnostic facts with independently authored expectations."""

from collections import Counter

SCORE_FIELDS = (
    "classification_correct",
    "change_context_correct",
    "localization_correct",
    "impact_linkage_correct",
    "expected_unknown_impact",
    "outcome_correct",
)


def _location(impact: dict) -> tuple:
    return impact["relative_path"], impact["line"], impact["expression"]


def _change_fact(change: dict) -> tuple:
    return (
        change["kind"],
        change["classification"],
        tuple(change["field"]),
        tuple(change["operation"]) if change["operation"] is not None else None,
        change["section"],
        change["status"],
        change["media_type"],
        change["old_pointer"],
        change["new_pointer"],
    )


def score(
    report: dict, label: dict, context: dict | None, *, diagnostics_only: bool
) -> dict:
    diagnostic = report.get("diagnostic", {})
    changes = diagnostic.get("changes", [])
    impacts = diagnostic.get("impacts", [])
    observed = [impact for impact in impacts if impact["status"] == "observed"]
    facts = {
        (change["kind"], change["classification"], tuple(change["field"]))
        for change in changes
    }
    classified = [
        [kind, severity, list(fields)] for kind, severity, fields in sorted(facts)
    ]
    localized = [list(location) for location in sorted(map(_location, observed))]
    reasons = sorted(
        {impact["reason"] for impact in impacts if impact["status"] == "unknown"}
    )
    context_correct = linkage_correct = None
    if context is not None:
        actual = {change["id"]: _change_fact(change) for change in changes}
        expected = [_change_fact(change) for change in context["changes"]]
        context_correct = Counter(map(_change_fact, changes)) == Counter(expected)
        linked_kind = context["observed_change_kind"]
        if linked_kind is not None:
            (linked,) = [fact for fact in expected if fact[0] == linked_kind]
            linkage_correct = Counter(
                (_location(impact), actual.get(impact["change_id"]))
                for impact in observed
            ) == Counter(
                (tuple(location), linked) for location in label["localizations"]
            )
    expected_outcome = label["outcome"]
    if diagnostics_only and expected_outcome == "ready_for_human_review":
        expected_outcome = "unavailable"
    return {
        "classification_correct": (
            classified == sorted(label["changes"]) if "changes" in label else None
        ),
        "change_context_correct": context_correct,
        "localization_correct": (
            localized == sorted(label["localizations"])
            if "localizations" in label
            else None
        ),
        "impact_linkage_correct": linkage_correct,
        "expected_unknown_impact": set(label.get("unknown_reasons", ()))
        <= set(reasons),
        "outcome_correct": (
            report["status"] == expected_outcome
            and ("error" not in label or label["error"] in report["detail"])
        ),
        "classifications": classified,
        "localizations": localized,
        "unknown_impact_reasons": reasons,
    }
