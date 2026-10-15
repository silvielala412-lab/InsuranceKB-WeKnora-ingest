"""Preserve complete policy chapters with page-bound evidence in local previews."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .contracts import PluginFieldResult, V5CandidatePreview
from .m152_gapfill import _replace_preview_fields
from .rule_value_projection import _field, _value_text
from .source_evidence import SourcePage


def policy_section(
    pages: Sequence[SourcePage], title: str, end_title: str
) -> tuple[tuple[SourcePage, str], ...]:
    """Find body headings, ignoring the introductory contents page and mentions."""

    def heading(label: str):
        return re.compile(r"(?m)^\s*\d+\s*\.\s*\d+\s+" + re.escape(label) + r"(?:\s|$)")

    start, end = heading(title), heading(end_title)
    active = False
    spans = []
    for page in sorted(pages, key=lambda p: p.page_number):
        if page.document_name != "保险条款.pdf" or page.page_number <= 1:
            continue
        if not active:
            match = start.search(page.text)
            if match is None:
                continue
            begin, search_from = match.start(), match.end()
            active = True
        else:
            begin = search_from = 0
        stop = end.search(page.text, search_from)
        quote = page.text[begin : stop.start() if stop else len(page.text)].strip()
        if quote:
            spans.append((page, quote))
        if stop:
            return tuple(spans)
    # An unbounded section cannot safely replace a field with the remainder
    # of the PDF: disease definitions and appendices often mention this field.
    return ()


def project_policy_sections(
    preview: V5CandidatePreview, pages: Sequence[SourcePage]
) -> V5CandidatePreview:
    fields = {field.field_id: field for field in preview.fields}
    updates: dict[str, PluginFieldResult] = {}

    def apply(field_id: str, spans: Sequence[tuple[SourcePage, str]]):
        if spans and field_id in fields:
            updates[field_id] = _field(preview, field_id, "\n\n".join(q for _, q in spans), spans)

    exclusions = policy_section(pages, "责任免除", "健康管理服务")
    if not exclusions:
        exclusions = policy_section(pages, "责任免除", "保险费的支付")
    apply("exclusions", exclusions)
    apply("premium_grace_period", policy_section(pages, "宽限期", "效力中止与恢复"))
    claims = policy_section(pages, "保险事故通知", "犹豫期")
    if preview.product_id == "596" and claims:
        # Appendices 3-7 are named by the claim chapter. Keep concrete steps,
        # documents, deadlines and denial consequences instead of a referral.
        appendix = tuple(
            (page, page.text)
            for page in pages
            if page.document_name == "保险条款.pdf" and 32 <= page.page_number <= 37
        )
        claims = (*claims, *appendix)
    apply("claim_application_deadline_and_documents", claims)
    apply("dividend_rules", policy_section(pages, "保单红利", "保险期间"))
    period = policy_section(pages, "保险期间", "责任免除")
    if period and "coverage_period" in fields:
        old = fields["coverage_period"]
        value = "\n\n".join(q for _, q in period)
        if old.state == "present" and value not in _value_text(old.value):
            value = _value_text(old.value) + "\n\n" + value
        field = _field(preview, "coverage_period", value, period)
        updates[field.field_id] = field.model_copy(
            update={"evidence": tuple(dict.fromkeys((*old.evidence, *field.evidence)))}
        )
    payment = policy_section(pages, "保险费的支付", "宽限期")
    if payment and "premium_payment_frequency" in fields:
        old = fields["premium_payment_frequency"]
        contract_text = "\n\n".join(q for _, q in payment)
        value = _value_text(old.value) if old.state == "present" else ""
        if contract_text not in value:
            value = value + "\n\n" + contract_text
        field = _field(preview, "premium_payment_frequency", value.strip(), payment)
        updates[field.field_id] = field.model_copy(
            update={"evidence": tuple(dict.fromkeys((*old.evidence, *field.evidence)))}
        )
    responsibility = (
        policy_section(pages, "保险责任", "保险期间")
        if preview.insurance_class == "终身寿险"
        else ()
    )
    if responsibility:
        apply("coverage_responsibilities", responsibility)
        if preview.insurance_class == "终身寿险":
            reduced = policy_section(pages, "减额交清", "合同构成")
            apply("death_benefit_rules", (*responsibility, *reduced))
    elif preview.insurance_class == "终身寿险":
        death = policy_section(pages, "保险责任", "保单红利")
        dividend = policy_section(pages, "保单红利", "保险期间")
        apply("coverage_responsibilities", (*death, *dividend))
        apply("death_benefit_rules", (*death, *dividend))
    for page in pages:
        if page.document_name != "保险条款.pdf":
            continue
        match = re.search(r"我们不接受增加基本保险金额的申请[。.]", page.text)
        if match:
            # The rule projection may already contain the more specific
            # 保全 rule (e.g. "加保、交费频次变更不可受理").  Do not let the
            # general policy clause replace that value during post-processing.
            field = fields.get("coverage_increase_rules")
            quote = match.group().strip()
            if field is not None and field.state == "present":
                value = _value_text(field.value)
                if re.sub(r"\s+", "", quote) not in re.sub(r"\s+", "", value):
                    value = f"{value}\n\n{quote}".strip()
                merged = _field(preview, "coverage_increase_rules", value, ((page, quote),))
                updates["coverage_increase_rules"] = merged.model_copy(
                    update={"evidence": tuple(dict.fromkeys((*field.evidence, *merged.evidence)))}
                )
            else:
                apply("coverage_increase_rules", ((page, quote),))
            break
    return _replace_preview_fields(preview, updates) if updates else preview


__all__ = ["policy_section", "project_policy_sections"]
