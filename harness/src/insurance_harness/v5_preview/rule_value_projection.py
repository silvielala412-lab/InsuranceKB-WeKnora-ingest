"""Source-bound projections for product-scoped insurance rule tables.

The LLM remains responsible for the general schema extraction.  A small set of
high-risk rule fields is projected from the exact rule pages after extraction so
that a long payment matrix or underwriting table cannot be shortened into a
single summary.  The projection is deliberately conservative: it only emits a
value when the page contains a recognizable table or an explicit labeled rule.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from .contracts import CandidateEvidence, PluginFieldResult, V5CandidatePreview
from .m152_gapfill import _replace_preview_fields
from .source_evidence import SourcePage, classify_evidence
from .supplemental_rules import select_product_rule_pages

_AGE_ROW = re.compile(
    r"^(趸交|\d+\s*年交)\s+(\d+\s*-\s*\d+\s*岁)\s+"
    r"(\d+\s*-\s*\d+\s*岁)\s+(\d+\s*-\s*\d+\s*岁)\s+"
    r"(\d+\s*-\s*\d+\s*岁)$"
)
_INVESTIGATION_AGE = re.compile(r"^(\d+\s*-\s*\d+\s*周岁|\d+\s*周岁及以上)$")
_PAYMENT_ROW = re.compile(r"^保\s*(.+?)\s*[:：]\s*(.+?)\s*[；;]?$")


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line.replace("\r", "")).strip()


def _page_quote(page: SourcePage, needles: Iterable[str], *, limit: int = 1900) -> str | None:
    text = page.text
    for needle in needles:
        index = text.find(needle)
        if index >= 0:
            start = max(0, text.rfind("\n", 0, index - 300) + 1)
            quote = text[start : min(len(text), start + limit)].strip()
            if quote:
                return quote
    return None


def _evidence(preview: V5CandidatePreview, page: SourcePage, quote: str) -> CandidateEvidence:
    resolution = classify_evidence(
        (page,), quote, f"pdf:{page.document_name}#page={page.page_number}"
    )
    return CandidateEvidence(
        source_revision_id=preview.source_revision_id,
        locator=resolution.locator,
        quote=quote,
        verification_status=resolution.verification_status,
        verification_error=resolution.verification_error,
    )


def _field(
    preview: V5CandidatePreview, field_id: str, value: str, spans: Sequence[tuple[SourcePage, str]]
) -> PluginFieldResult:
    definition = next(field for field in preview.fields if field.field_id == field_id)
    return PluginFieldResult(
        ordinal=definition.ordinal,
        field_id=field_id,
        state="present",
        value=value,
        evidence=tuple(
            _evidence(preview, page, quote[start : start + 1900])
            for page, quote in spans
            for start in range(0, len(quote), 1900)
            if quote[start : start + 1900].strip()
        ),
    )


def _markdown_table(
    columns: Sequence[str], rows: Sequence[Sequence[str]], *, caption: str = ""
) -> str:
    def cell(value: str) -> str:
        return value.replace("|", "\\|").replace("\n", " ")

    header = "| " + " | ".join(cell(value) for value in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    return "\n".join(([caption] if caption else []) + [header, separator, *body])


def _age_table(pages: Sequence[SourcePage]) -> tuple[SourcePage, str] | None:
    for page in pages:
        rows: list[tuple[str, ...]] = []
        for line in page.text.splitlines():
            match = _AGE_ROW.match(_clean_line(line))
            if match:
                rows.append(tuple(re.sub(r"\s+", "", item) for item in match.groups()))
        if rows:
            quote = _page_quote(page, ("交费年期", "单被保险人"))
            if quote:
                return page, _markdown_table(
                    (
                        "交费年期",
                        "单被保险人·男",
                        "单被保险人·女",
                        "双被保险人·男",
                        "双被保险人·女",
                    ),
                    rows,
                    caption="投保年龄条件（按交费年期、被保险人人数和性别）",
                )
        for line in (_clean_line(item) for item in page.text.splitlines()):
            match = re.search(r"投保年龄\s*[：:]\s*(.+)$", line)
            if match and any(char.isdigit() for char in match.group(1)):
                quote = _page_quote(page, (line,))
                if quote:
                    return page, f"投保年龄：{match.group(1).rstrip('。；;')}"
    return None


def _investigation_table(pages: Sequence[SourcePage]) -> tuple[SourcePage, str] | None:
    for page in pages:
        rows: list[tuple[str, str, str, str]] = []
        for line in page.text.splitlines():
            normalized = re.sub(r"(\d)\s+(周岁及以上|周岁|万)", r"\1\2", _clean_line(line))
            cells = normalized.split()
            # A row must have exactly the source's four columns. Extra tokens
            # must never be silently sliced into a plausible but shifted row.
            if len(cells) == 4:
                age = re.sub(r"\s+", "", cells[0])
                if _INVESTIGATION_AGE.match(age):
                    thresholds = tuple(re.sub(r"\s+", "", cell) for cell in cells[1:4])
                    rows.append((age, *thresholds))
        if rows:
            return page, _markdown_table(
                ("年龄", "契调标准（人身险）", "有效财务证明（人身险）", "体检（寿险）"),
                rows,
                caption="累计风险保额触发标准",
            )
    return None


def _payment_term(pages: Sequence[SourcePage]) -> tuple[SourcePage, str] | None:
    for page in pages:
        raw_lines = [_clean_line(line) for line in page.text.splitlines()]
        for index, line in enumerate(raw_lines):
            if not re.search(r"交费年期|交费期限|交费期", line):
                continue
            # 1813 has a payment-period matrix. Keep every relationship row.
            rows: list[tuple[str, str]] = []
            for candidate in raw_lines[index + 1 : index + 8]:
                match = _PAYMENT_ROW.match(candidate.lstrip("•●▪- "))
                if match:
                    rows.append((match.group(1), match.group(2)))
                elif rows:
                    # The matrix is a consecutive block. Stop before the
                    # following explanatory constraint (e.g. ``至 60 岁``).
                    break
            if rows:
                quote = _page_quote(page, ("交费年期", "保 10 年"))
                if quote:
                    return page, _markdown_table(
                        ("保险期间", "交费年期"), rows, caption="交费期限与保险期间对应关系"
                    )
            # Other rule pages list the complete option set on the labeled line.
            match = re.search(r"交费(?:年期|期限|期)\s*[：:]\s*(.+)$", line)
            if match:
                option_text = match.group(1).rstrip("。；;")
                if option_text:
                    quote = _page_quote(page, (line,))
                    if quote:
                        return page, f"交费年期：{option_text}"
    return None


def _payment_frequency(pages: Sequence[SourcePage]) -> tuple[SourcePage, str] | None:
    for page in pages:
        for line in (_clean_line(item) for item in page.text.splitlines()):
            match = re.search(r"交费方式\s*[：:]\s*(.+)$", line)
            if match:
                value = match.group(1).rstrip("。；;")
                quote = _page_quote(page, (line,))
                if value and quote:
                    return page, f"交费方式：{value}"
    return None


def project_rule_fields(
    preview: V5CandidatePreview,
    pages: Sequence[SourcePage],
    *,
    bundle_tables: Sequence[tuple[SourcePage, str]] = (),
    field_ids: Sequence[str] = (
        "entry_age_range",
        "underwriting_investigation_requirements",
        "premium_payment_term",
        "premium_payment_frequency",
        "coverage_period",
        "purchase_limitations",
        "sum_assured_range",
        "eligible_occupation_classes",
        "insured_eligibility",
        "social_insurance_requirements",
        "product_bundle_rules",
        "coverage_increase_rules",
    ),
) -> V5CandidatePreview:
    """Replace only fields with exact, product-scoped rule evidence."""

    if not pages:
        return preview
    pages = select_product_rule_pages(
        tuple(pages),
        page_numbers=tuple(page.page_number for page in pages),
        product_id=preview.product_id,
        product_display_name=preview.product_display_name,
    )
    updates: dict[str, PluginFieldResult] = {}
    current = {field.field_id: field for field in preview.fields}
    for field_id in field_ids:
        if field_id == "entry_age_range":
            found = _age_table(pages)
        elif field_id == "underwriting_investigation_requirements":
            found = _investigation_table(pages)
        elif field_id == "premium_payment_term":
            found = _payment_term(pages)
        elif field_id == "premium_payment_frequency":
            found = _payment_frequency(pages)
        else:
            found = None
        if found is not None and any(field.field_id == field_id for field in preview.fields):
            page, value = found
            # Preserve all source rows in Evidence, including the tail of long
            # pages. Matching a convenient prefix does not prove a table tail.
            updates[field_id] = _field(preview, field_id, value, ((page, page.text),))
    if any(page not in pages for page, _ in bundle_tables):
        raise ValueError("RULE_TABLE_PAGE_SCOPE_MISMATCH")
    for field_id, value, spans in _additional_rules(preview, pages, bundle_tables):
        if field_id in field_ids and field_id in current:
            result = _field(preview, field_id, value, spans)
            old = current[field_id]
            if old.state == "present" and field_id in {
                "purchase_limitations",
                "insured_eligibility",
                "sum_assured_range",
            }:
                result = result.model_copy(
                    update={"evidence": tuple(dict.fromkeys((*old.evidence, *result.evidence)))}
                )
            updates[field_id] = result
    return _replace_preview_fields(preview, updates) if updates else preview


def _rule_section(pages: Sequence[SourcePage], title: str) -> tuple[tuple[SourcePage, str], ...]:
    start = re.compile(r"(?m)^\s*\d+[.．、]\s*" + re.escape(title) + r"\s*[：:]")
    stop = re.compile(r"(?m)^\s*(?:\d+[.．、]\s*[^\n：:]+[：:]|附件\s*\d+\s*[：:])")
    spans = []
    active = False
    for page in pages:
        text = page.text
        if not active:
            match = start.search(text)
            if match is None:
                continue
            begin = match.start()
            search_from = match.end()
            active = True
        else:
            begin = search_from = 0
        end = stop.search(text, search_from)
        spans.append((page, text[begin : end.start() if end else len(text)].strip()))
        if end:
            break
    return tuple((page, quote) for page, quote in spans if quote)


def _value_text(value) -> str:
    return "\n".join(value) if isinstance(value, tuple) else str(value or "")


def _additional_rules(preview: V5CandidatePreview, pages: Sequence[SourcePage], bundle_tables):
    sections = {
        title: _rule_section(pages, title)
        for title in (
            "保险期间",
            "交费期、保险期间与最大投保年龄的关系",
            "起保点要求",
            "最低保费",
            "职业加费",
            "核保规则",
            "险种组合规则",
            "最高保额限制",
        )
    }
    period = sections["保险期间"]
    rows = []
    for _, quote in period:
        for line in quote.splitlines():
            match = re.search(r"(\d+\s*-\s*\d+\s*岁)\s*[:：]\s*(.+)", line)
            if match:
                rows.append(match.groups())
    if rows:
        yield "coverage_period", _markdown_table(("投保年龄", "可选保险期间"), rows), period
    elif period:
        yield "coverage_period", "\n".join(q for _, q in period), period
    limits = (
        *sections["交费期、保险期间与最大投保年龄的关系"],
        *sections["起保点要求"],
        *sections["最低保费"],
    )
    if limits:
        previous = next(f for f in preview.fields if f.field_id == "purchase_limitations")
        text = "\n".join(quote for _, quote in limits)
        if previous.state == "present":
            old = _value_text(previous.value)
            if re.sub(r"\s+", "", text) not in re.sub(r"\s+", "", old):
                text = old + "\n" + text
            else:
                text = old
        yield "purchase_limitations", text, limits
    minimum = sections["最低保费"]
    if minimum:
        text = "\n".join(q for _, q in minimum)
        old = next(f for f in preview.fields if f.field_id == "sum_assured_range")
        if old.state == "present" and "最低保费" not in _value_text(old.value):
            text = _value_text(old.value) + "\n" + text
        yield "sum_assured_range", text, minimum
    # Spaced PDF characters in the section title are normalized for discovery,
    # while the returned evidence remains the original source quotation.
    for page in pages:
        match = re.search(
            r"(?ms)^\s*\d+[.．、]\s*最\s*高\s*保\s*额\s*限\s*制\s*[:：].*?(?=^\s*\d+[.．、]|\Z)",
            page.text,
        )
        if match:
            quote = match.group().strip()
            starting = sections["起保点要求"]
            value = "\n".join((*[q for _, q in starting], quote))
            yield "sum_assured_range", value, (*starting, (page, quote))
            break
    for field_id, title in (
        ("eligible_occupation_classes", "职业加费"),
        ("insured_eligibility", "核保规则"),
    ):
        spans = sections[title]
        if spans:
            text = "\n".join(q for _, q in spans)
            old = next(f for f in preview.fields if f.field_id == field_id)
            if field_id == "insured_eligibility" and old.state == "present":
                if re.sub(r"\s+", "", text) not in re.sub(r"\s+", "", _value_text(old.value)):
                    text = _value_text(old.value) + "\n" + text
                else:
                    text = _value_text(old.value)
            yield field_id, text, spans
    # 保全规则中的社保动作是一个独立的投保/保全事实，不能让模型从
    # 医保结算或免赔额说明中臆测。只在页面明确写出“可变更社保标识”
    # （或相反的不可受理）时投影，并保留原页证据。
    for page in pages:
        match = re.search(
            r"(?ms)^\s*\d+[.．、]\s*档次保障变更.*?(?=^\s*\d+[.．、]|\Z)",
            page.text,
        )
        if match and re.search(r"社保标识|社会医疗保险", match.group()):
            quote = match.group().strip()
            yield "social_insurance_requirements", quote, ((page, quote),)
    bundle = sections["险种组合规则"]
    if bundle:
        appendix = tuple(
            (page, page.text)
            for page in pages
            if "险种搭配表" in page.text
            or re.search(rf"(?m)^\s*{re.escape(preview.product_id)}\s+", page.text)
        )
        if bundle_tables:
            appendix_text = "\n\n".join(table for _, table in bundle_tables)
        else:
            # Preserve every continuation page if no geometric table was given.
            # Do not guess merged-cell scope from flattened PDF text.
            appendix_text = "\n\n".join(q for _, q in appendix)
        yield (
            "product_bundle_rules",
            "\n".join(q for _, q in bundle) + ("\n\n" + appendix_text if appendix_text else ""),
            (*bundle, *appendix),
        )
    for page in pages:
        match = re.search(
            r"(?m)^\s*\d+[.．、]\s*加保、交费频次变更\s*\n\s*不可受理[。；]?", page.text
        )
        if match:
            yield "coverage_increase_rules", match.group().strip(), ((page, match.group().strip()),)
        bundle_match = re.search(
            r"(?m)^\s*\d+[.．、]\s*新增附险、交费频次变更\s*\n\s*不可受理[。；]?", page.text
        )
        if bundle_match:
            quote = bundle_match.group().strip()
            yield "product_bundle_rules", "保全阶段：\n" + quote, ((page, quote),)


__all__ = ["project_rule_fields"]
