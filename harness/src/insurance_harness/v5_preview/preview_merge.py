"""Overlay completed field results without discarding an existing full preview."""

from __future__ import annotations

from .contracts import PluginFieldResult
from .m152_gapfill import _replace_preview_fields
from .trial_contracts import ProviderTrialProduct


def overlay_product_fields(
    baseline: ProviderTrialProduct, latest: ProviderTrialProduct
) -> ProviderTrialProduct:
    identity = (
        "product_id",
        "product_version_id",
        "schema_id",
        "source_manifest_sha256",
        "source_revision_id",
    )
    if any(getattr(baseline, key) != getattr(latest, key) for key in identity):
        raise ValueError("PREVIEW_MERGE_IDENTITY_MISMATCH")
    if baseline.preview is None or latest.preview is None:
        raise ValueError("PREVIEW_MERGE_PREVIEW_REQUIRED")
    # A targeted rerun contains unknown placeholders for fields it did not run.
    # Only present, evidence-backed values overlay the full baseline. Explicit
    # negatives are reconsidered by field-specific admission, not this merge.
    updates = {
        field.field_id: PluginFieldResult(
            ordinal=field.ordinal,
            field_id=field.field_id,
            state=field.state,
            value=field.value,
            evidence=field.evidence,
        )
        for field in latest.preview.fields
        if field.state == "present"
        and field.evidence
        and all(e.verification_status in {"VERIFIED", "NORMALIZED_MATCH"} for e in field.evidence)
    }
    attempts = list(baseline.attempts)
    known = {attempt.response_id for attempt in attempts if attempt.response_id}
    for attempt in latest.attempts:
        if attempt.response_id and attempt.response_id not in known:
            attempts.append(attempt.model_copy(update={"attempt": len(attempts) + 1}))
            known.add(attempt.response_id)
    return baseline.model_copy(
        update={
            "preview": _replace_preview_fields(baseline.preview, updates),
            "attempts": tuple(attempts),
        }
    )


__all__ = ["overlay_product_fields"]
