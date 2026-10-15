from types import SimpleNamespace

import pytest

from insurance_harness.v5_preview.api import FixturePreviewPlugin, _compiler
from insurance_harness.v5_preview.catalog import load_v5_catalog
from insurance_harness.v5_preview.contracts import IngestRequest
from insurance_harness.v5_preview.policy_section_projection import (
    policy_section,
    project_policy_sections,
)
from insurance_harness.v5_preview.preview_merge import overlay_product_fields
from insurance_harness.v5_preview.rule_value_projection import _field, project_rule_fields
from insurance_harness.v5_preview.source_evidence import SourcePage
from insurance_harness.v5_preview.source_table_projection import (
    expanded_table_rows,
    restore_proven_superscript,
)
from insurance_harness.v5_preview.trial_contracts import (
    ProviderAttemptReceipt,
    ProviderTrialProduct,
)


def preview(pid="1813", insurance_class="重疾险"):
    schema = load_v5_catalog().schema_for(insurance_class)
    return _compiler(FixturePreviewPlugin()).compile(
        IngestRequest(
            source_revision_id="revision-a",
            catalog_id="insurance-product-schema-v5",
            schema_id=schema.schema_id,
            product_id=pid,
            product_version_id=pid + "@v1",
            product_display_name="测试保险",
            reviewed_insurance_class=insurance_class,
        )
    )


def page(number, text, name="规则.pdf"):
    return SourcePage(document_name=name, document_sha256="a" * 64, page_number=number, text=text)


def field(candidate, fid):
    return next(f for f in candidate.fields if f.field_id == fid)


def test_investigation_units_and_each_column_survive_pdf_spaces():
    source = page(
        1,
        "本规则仅适用于测试保险（1837）；未涉及\n"
        "18-45 周岁 >1500 万 >1500 万 >1500 万\n"
        "66-70 周岁 通用规则 通用规则 >200 万\n"
        "71 周岁及以上 通用规则 通用规则 >100 万\n",
    )
    candidate = preview("1837", "终身寿险")
    result = project_rule_fields(candidate, (source,))
    value = field(result, "underwriting_investigation_requirements").value
    assert "| 18-45周岁 | >1500万 | >1500万 | >1500万 |" in value
    assert "| 71周岁及以上 | 通用规则 | 通用规则 | >100万 |" in value
    broken = source.model_copy(
        update={
            "text": (
                "本规则仅适用于测试保险（1837）；未涉及\n18-45周岁 >1500 万 多余 >1500万 >1500万"
            )
        }
    )
    assert (
        field(
            project_rule_fields(candidate, (broken,)), "underwriting_investigation_requirements"
        ).state
        == "unknown"
    )


def test_payment_matrix_stops_before_following_limits_and_keeps_all_rows():
    source = page(
        1,
        "本规则仅适用于测试保险（1813）；未涉及\n"
        "4. 交费年期：\n保 10 年：10 年交\n保 15 年：15 年交\n"
        "保 20 年：10/15/20 年交\n保 30 年、保至 60 岁、保至 70 岁：10/15/20/30 年交\n"
        "5. 交费期、保险期间与最大投保年龄的关系：\n保至60岁：交费期+投保年龄≤60岁\n",
    )
    value = field(project_rule_fields(preview(), (source,)), "premium_payment_term").value
    assert value.count("\n| ") == 6
    assert "10/15/20/30 年交" in value
    assert "≤60岁" not in value


def test_rule_product_scope_and_table_pages_are_checked():
    with pytest.raises(ValueError, match="PRODUCT_SCOPE"):
        project_rule_fields(
            preview(), (page(1, "本规则仅适用于其他保险（594）；未涉及\n2.交费年期：10年交"),)
        )
    selected = page(1, "本规则仅适用于测试保险（1813）；未涉及")
    with pytest.raises(ValueError, match="TABLE_PAGE_SCOPE"):
        project_rule_fields(preview(), (selected,), bundle_tables=((page(3, "其他表"), "表"),))


def test_long_source_evidence_retains_tail_and_exact_page():
    source = page(3, "长原文" * 900 + "最后一项条件")
    result = _field(preview(), "product_bundle_rules", source.text, ((source, source.text),))
    assert "".join(e.quote for e in result.evidence) == source.text
    assert all(
        e.verification_status == "VERIFIED" and e.locator.endswith("#page=3")
        for e in result.evidence
    )


def test_policy_sections_ignore_contents_and_require_closed_body_headings():
    pages = (
        page(1, "2.1 责任免除\n3.1 健康管理服务", "保险条款.pdf"),
        page(2, "2.1 责任免除\n第一项\n第二项", "保险条款.pdf"),
        page(3, "第三项\n2.2 其他免责条款\n例外\n3.1 健康管理服务\n服务内容", "保险条款.pdf"),
    )
    spans = policy_section(pages, "责任免除", "健康管理服务")
    assert [p.page_number for p, _ in spans] == [2, 3]
    assert "例外" in spans[-1][1] and "服务内容" not in spans[-1][1]
    assert policy_section(pages[:2], "责任免除", "健康管理服务") == ()
    value = field(project_policy_sections(preview("596", "医疗险"), pages), "exclusions").value
    assert "第三项" in value and "服务内容" not in value


def test_policy_clause_does_not_erase_specific_rule_coverage_increase_detail():
    candidate = preview("1837", "终身寿险")
    rule = page(
        1,
        "本规则仅适用于测试保险（1837）；未涉及\n"
        "3. 加保、交费频次变更\n不可受理。",
        "保全规则.pdf",
    )
    clause = page(2, "我们不接受增加基本保险金额的申请。", "保险条款.pdf")

    projected = project_rule_fields(candidate, (rule,))
    projected = project_policy_sections(projected, (clause,))
    result = field(projected, "coverage_increase_rules")

    assert result.state == "present"
    assert "加保、交费频次变更" in result.value
    assert "不接受增加基本保险金额" in result.value
    assert len(result.evidence) == 2


def test_social_insurance_projection_uses_explicit保全_action():
    candidate = preview("596", "医疗险")
    rule = page(
        3,
        "本规则仅适用于测试保险（596）；未涉及\n"
        "2. 档次保障变更\n可变更社保标识。\n"
        "3. 新增附险、交费频次变更\n不可受理。",
        "保全规则.pdf",
    )

    result = project_rule_fields(candidate, (rule,))
    social = field(result, "social_insurance_requirements")

    assert social.state == "present"
    assert "可变更社保标识" in social.value
    assert "医保结算" not in social.value


def test_geometric_merged_cell_expands_but_an_empty_bordered_cell_does_not():
    merged, blank = (10, 10, 20, 30), (10, 30, 20, 40)
    rows = [
        SimpleNamespace(cells=[(0, 10, 10, 20), merged], bbox=(0, 10, 20, 20)),
        SimpleNamespace(cells=[(0, 20, 10, 30), None], bbox=(0, 20, 20, 30)),
        SimpleNamespace(cells=[(0, 30, 10, 40), blank], bbox=(0, 30, 20, 40)),
    ]
    table = SimpleNamespace(
        rows=rows,
        cells=[c for r in rows for c in r.cells if c],
        extract=lambda: [["1056", "趸交、3年交不可附加"], ["589", None], ["890", ""]],
    )
    expanded = expanded_table_rows(table)
    assert expanded[1][1] == "趸交、3年交不可附加"
    assert expanded[2][1] == ""


def test_formula_exponent_is_repaired_only_with_pdf_geometry():
    value = "(1+1.75%)(n-1)"
    normal = [{"text": c, "size": 10.5} for c in "(1+1.75%)"]
    small = [{"text": c, "size": 6.8} for c in "(n-1)"]
    assert restore_proven_superscript(value, normal + small) == "(1+1.75%)^(n-1)"
    assert restore_proven_superscript(value, [{"text": c, "size": 10.5} for c in value]) == value


def product(candidate, response_id):
    attempt = ProviderAttemptReceipt(
        attempt=1,
        outcome="PRESERVED",
        response_id=response_id,
        response_model="qwen-plus",
        finish_reason="stop",
        prompt_tokens=1,
        completion_tokens=1,
        total_tokens=2,
        error_code="EXTRACTION_GAP_REVIEW_REQUIRED",
    )
    return ProviderTrialProduct.model_construct(
        product_id=candidate.product_id,
        product_version_id=candidate.product_version_id,
        schema_id=candidate.schema_id,
        source_revision_id=candidate.source_revision_id,
        source_manifest_sha256="b" * 64,
        preview=candidate,
        attempts=(attempt,),
    )


def test_targeted_merge_keeps_baseline_fields_and_adds_new_verified_value_and_receipts():
    from insurance_harness.v5_preview.m152_gapfill import _replace_preview_fields

    original = preview()
    source = page(1, "交费年期：10年交")
    targeted = _replace_preview_fields(
        original,
        {
            "premium_payment_term": _field(
                original, "premium_payment_term", "10年交", ((source, source.text),)
            ),
        },
    )
    # A targeted rerun marks an existing baseline fact as an unknown placeholder.
    targeted = targeted.model_copy(
        update={
            "fields": tuple(
                f.model_copy(update={"state": "unknown", "value": None, "evidence": ()})
                if f.field_id == "product_name"
                else f
                for f in targeted.fields
            )
        }
    )
    merged = overlay_product_fields(product(original, "old"), product(targeted, "new"))
    assert field(merged.preview, "product_name").value == "测试保险"
    assert field(merged.preview, "premium_payment_term").value == "10年交"
    assert [a.attempt for a in merged.attempts] == [1, 2]
    assert [a.response_id for a in merged.attempts] == ["old", "new"]
    assert len(overlay_product_fields(merged, product(targeted, "new")).attempts) == 2
    with pytest.raises(ValueError, match="IDENTITY_MISMATCH"):
        overlay_product_fields(
            merged, product(targeted, "new").model_copy(update={"source_manifest_sha256": "c" * 64})
        )
