from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldExtractionProfile:
    scan_all_materials: bool
    preserve_document_diversity: bool
    neighbor_pages: int
    exhaustive_items: bool
    semantic_terms: tuple[str, ...]
    instruction: str
    preferred_document_terms: tuple[str, ...] = ()
    required_evidence_document_terms: tuple[str, ...] = ()


_PROFILES: dict[str, FieldExtractionProfile] = {
    "special_coverage_and_exclusion_tags": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "既往症",
            "既往疾病",
            "特别约定",
            "条件承保",
            "加费承保",
            "除外承保",
            "职业加费",
            "特定疾病除外",
            "不承担保险责任",
        ),
        instruction=(
            "特殊承保与除外标签：只抽取产品特定的‘具体对象+承保方向’，遍历条款、说明书和正式特别约定，"
            "例如‘既往症不可赔’、‘某疾病条件承保’或‘职业加费承保’，不能只写‘条件承保/除外不保’。"
            "可保、不可赔、条件承保的方向必须与直接证据一致；Schema value_guidance 中的标签只是示例，"
            "不得据此推断产品事实。每个标签提供独立 Evidence。仅出现一般‘责任免除’章节、自杀、战争、"
            "故意犯罪等通用免责时，不得填入本字段；没有正式特别约定或明确产品特定条件时返回 unknown，"
            "不得推断‘无特殊约定’。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "exclusions": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=2,
        exhaustive_items=True,
        semantic_terms=(
            "责任免除",
            "除外责任",
            "不承担保险责任",
            "不予给付",
            "不负责赔偿",
            "下列情形之一",
        ),
        instruction=(
            "责任免除：遍历全部材料和条款续页，只整理明确适用于当前合同的正式免责。按原子免责"
            "情形逐项编号，保留前置条件、例外、适用责任和条款中的完整限定；不得用‘等’、"
            "‘包括但不限于’、目录标题或‘详见条款’代替已列出的项目。每个项目必须有保险条款中"
            "直接支持该项目的独立 Evidence；单条 quote 只支持一个原子免责且不超过600字符，"
            "不得把整页免责作为一条 Evidence。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "out_of_hospital_special_drug_coverage": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=2,
        exhaustive_items=True,
        semantic_terms=(
            "院外购药",
            "院外药品费用",
            "特定药品",
            "药品清单",
            "药品处方",
            "指定药店",
            "购药申请",
            "用药审核",
        ),
        instruction=(
            "外购药/特药责任：必须跨产品说明书与保险条款合并，说明书摘要不能视为完整答案。"
            "按责任逐项保留药品/疾病范围、医院诊断、处方要求、购药渠道或指定药店、事前申请/"
            "审核、购药时限、额度、免赔额、赔付比例、材料要求和除外限制；材料出现哪一项就必须"
            "写入哪一项。每个原子规则提供直接 Evidence，并写清适用责任或计划。保险条款中的"
            "正式责任必须至少提供一条条款 Evidence，不能只引用产品说明书或服务手册。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "reimbursable_expense_scope": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=2,
        exhaustive_items=True,
        semantic_terms=(
            "医疗费用范围",
            "合理且必要",
            "实际支出",
            "床位费",
            "药品费",
            "材料费",
            "检查费",
            "治疗费",
            "手术费",
            "社会医疗保险目录",
        ),
        instruction=(
            "报销范围：不得只返回‘合理且必要的医疗费用’等摘要。跨页、跨责任列出材料明确的"
            "费用项目，并保留实际发生/合理且必要、社保目录内外、医院或科室、责任/计划、扣除项、"
            "不纳入费用和其他计算限制。费用项目有清单时逐项写全，每项或同一完整清单提供直接 "
            "Evidence。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "reimbursement_rate_rules": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=2,
        exhaustive_items=True,
        semantic_terms=(
            "给付比例",
            "赔付比例",
            "报销比例",
            "社会医疗保险身份",
            "社会医疗保险结算",
            "未使用社会医疗保险",
            "预审核",
        ),
        instruction=(
            "报销比例：按保险责任和结算场景逐项抽取比例，分别保留有无社会医疗保险身份、是否"
            "使用社会医疗保险结算、是否完成预审核、医保目录内外等改变比例的条件。不得把不同"
            "责任的比例合并为一个通用比例；每项比例及其条件必须提供保险条款 Evidence。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "claim_application_deadline_and_documents": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=2,
        exhaustive_items=True,
        semantic_terms=(
            "保险事故通知",
            "保险金申请人",
            "申请保险金",
            "证明和资料",
            "申请材料",
            "诉讼时效",
            "理赔时效",
            "作出核定",
            "履行给付保险金义务",
        ),
        instruction=(
            "理赔申请时效与申请材料：分别抽取保险事故通知时限、客户申请/诉讼时效、保险公司"
            "核定时效、保险金给付时效和申请材料，不能把这些概念合并成一句概括。不得把保险公司"
            "的核定或给付时效写成客户申请时效；原文没有客户申请/诉讼时效时应明确材料未载明，"
            "不得用5日核定、30日核定等处理期限代替。材料清单按身故、医疗、疾病、伤残、失能等"
            "责任或理赔类型分组，"
            "逐项保留申请书、身份/关系证明、诊断或鉴定、病历、费用票据/清单及条款要求的其他文件；"
            "每个分组和时效提供直接 Evidence。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "policyholder_rights": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "保单贷款",
            "自动垫交",
            "减额交清",
            "减少基本保险金额",
            "现金价值",
            "解除合同",
            "保单红利",
        ),
        instruction=(
            "保单权益：遍历全部条款，逐项抽取当前合同明确享有的红利、现金价值、保单贷款、"
            "自动垫交、减额交清、减保、退保等权益及其条件和限制；Schema 列表只是示例，不是"
            "固定全集。健康服务不能冒充保单权益，附加险不得继承仅适用于主险的权益。每项权益"
            "必须有直接支持该项的独立 Evidence；未约定时不得补充。对材料明确写出的权益，还要"
            "保留办理条件、办理材料、处理期限、返还或给付内容和限制，不能只输出权益名称标签。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
    "medical_service_benefits": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "就医绿通",
            "在线问诊",
            "专家会诊",
            "门诊预约",
            "住院安排",
            "陪诊",
            "费用垫付",
            "预赔",
            "闪赔",
            "线上理赔",
            "康复护理",
        ),
        instruction=(
            "增值服务：跨产品材料、服务手册和准入清单合并全部明确适用的服务，Schema 列表只是"
            "示例，不得直接把 Schema 示例标签当成答案；除非材料逐字出现并有 Evidence，否则禁止"
            "只返回‘就医绿通、费用垫付、预赔、闪赔、线上理赔’。value 必须使用材料中的准确服务"
            "名称逐项输出，每项写成‘服务名称：次数/额度；关键申请条件或限制’。保留服务内容、"
            "准入对象、使用次数/额度、申请条件、"
            "办理流程、服务期限、地区/机构限制和不适用情形；不要把多个服务压成‘就医服务等’。"
            "每项服务提供直接 Evidence，不能把保险责任当成增值服务。"
        ),
        preferred_document_terms=("服务手册",),
    ),
    "product_faq": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("产品问答", "产品Q&A", "产品FAQ", "销售问答", "常见问题"),
        instruction=(
            "产品Q&A：只保留明确适用于当前产品的官方产品问答或销售问答，保留完整问题、"
            "回答和适用条件。健康服务手册中的服务申请FAQ属于服务说明，不能冒充产品Q&A。"
            "缺少产品问答材料时返回unknown，不生成问答填补，也不借用其他产品的问答。"
        ),
        preferred_document_terms=("产品问答", "Q&A", "销售", "培训"),
    ),
    "waiting_period": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "等待期",
            "观察期",
            "合同生效之日起",
            "不受等待期限制",
            "等待期内",
        ),
        instruction=(
            "等待期：完整抽取等待期时长、起算点、适用责任、意外原因是否例外、等待期内发生"
            "保险事故的处理后果，以及续保/重新投保等特殊例外；不得只返回天数。每个组成部分"
            "都要有直接 Evidence。"
        ),
        preferred_document_terms=("条款",),
        required_evidence_document_terms=("条款",),
    ),
}


# Rule documents are a separate evidence role from the ordinary product
# materials.  Keep these profiles out of BUSINESS_PRIORITY_FIELD_IDS so the
# historical M160 budget does not silently change, while allowing targeted
# rule runs to scan the complete rule material and preserve its tables.
_RULE_PROFILES: dict[str, FieldExtractionProfile] = {
    "entry_age_range": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("投保年龄", "年龄段", "最大投保年龄", "周岁"),
        instruction=(
            "投保年龄：优先抽取正式投保规则中的年龄段和适用产品，逐项保留年龄上下限、"
            "儿童/成人分段及与保险期间、交费期联动的条件。不能只写一个总范围，也不能用"
            "产品说明书摘要覆盖投保规则中的分段限制。"
        ),
        preferred_document_terms=("投保规则",),
    ),
    "coverage_period": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("保险期间", "保障期间", "至60岁", "至70岁", "定期"),
        instruction=(
            "保险期间：按投保年龄段逐项保留可选保障期间，并保留‘至某年龄’与固定年期的"
            "区别。投保规则中的年龄—期间表必须完整输出，不能只返回一串年限。"
        ),
        preferred_document_terms=("投保规则",),
    ),
    "premium_payment_term": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("交费年期", "缴费年期", "交费期限", "交费期", "年交"),
        instruction=(
            "交费期限：按保险期间逐行抽取允许的交费年期，完整保留多值组合；不要把‘保20年"
            "可10/15/20年交’概括成一个值，也不要把交费年期和交费方式混为一项。"
        ),
        preferred_document_terms=("投保规则",),
    ),
    "premium_payment_frequency": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("交费方式", "缴费方式", "年交", "月交", "趸交"),
        instruction=(
            "交费方式：只抽取原文明确的年交、月交、趸交等频次。若投保/保全规则明确禁止"
            "某种交费频次变更，须保留‘不可受理’这一否定结论及其证据。"
        ),
        preferred_document_terms=("投保规则", "保全规则"),
    ),
    "purchase_limitations": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "购买限制", "起保点", "最低保费", "最高保额", "累计保额", "最大投保年龄",
            "风险保额", "不允许超过",
        ),
        instruction=(
            "购买限制：遍历投保规则中的起保点、最低保费、最高/累计保额、风险保额和年龄限制。"
            "按‘条件—数值—适用产品/责任’逐项输出；最低保费不能映射成基本保险金额，累计"
            "上限不能只写成普通保额范围。"
        ),
        preferred_document_terms=("投保规则", "费率表"),
    ),
    "product_bundle_rules": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "险种组合", "产品组合", "搭配表", "可单独投保", "允许附加", "不允许附加",
            "新增附加险", "组合规则",
        ),
        instruction=(
            "险种组合：逐行保留主险与附加险代码/简称、允许或禁止关系、附加条件和适用对象。"
            "‘可以单独投保’、‘允许附加’、‘不允许附加’必须分别表达；不能只写‘支持组合’，"
            "也不能把保全变更限制误写成新契约销售搭配。"
        ),
        preferred_document_terms=("投保规则", "保全规则"),
    ),
    "sum_assured_range": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("最高保额", "累计保额", "基本保险金额", "责任保额", "不允许超过"),
        instruction=(
            "保额范围：区分基本保险金额、责任保额、累计责任上限和风险保额。投保规则中的"
            "‘累计不超过’属于限制条件，必须连同涉及险种和数值保留，不能只输出单一保额数字。"
        ),
        preferred_document_terms=("投保规则", "费率表"),
    ),
    "eligible_occupation_classes": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("职业类别", "职业范围", "职业加费", "EM50", "EM100", "拒保"),
        instruction=(
            "职业规则：分开记录可投保职业类别、职业加费、EM系数和拒保条件。职业加费不能"
            "被概括为‘可投保职业’，也不能据此推断所有职业均可承保。"
        ),
        preferred_document_terms=("投保规则",),
    ),
    "underwriting_investigation_requirements": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=(
            "核保规则", "体检", "契调", "契约调查", "财务标准", "财务证明", "EM", "拒保",
        ),
        instruction=(
            "契约调查与核保：分别抽取体检、契调、财务证明、EM阈值及拒保条件，保留触发年龄、"
            "保额或健康条件。‘EM≤200标准体、EM＞200拒保’属于明确规则；不能把它改写成泛化"
            "的投保范围或核保方式。"
        ),
        preferred_document_terms=("投保规则", "契约调查"),
    ),
    "social_insurance_requirements": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("社保要求", "社会医疗保险", "社保标识", "变更社保", "档次保障变更"),
        instruction=(
            "社保要求：区分投保时是否要求社保、社保档次如何影响责任/费率，以及保全阶段是否"
            "允许变更社保标识。保全规则明确‘可变更’或‘不可受理’时，必须保留动作和否定方向，"
            "不能只输出一个社保标签。"
        ),
        preferred_document_terms=("保全规则", "投保规则"),
    ),
    "coverage_increase_rules": FieldExtractionProfile(
        scan_all_materials=True,
        preserve_document_diversity=True,
        neighbor_pages=1,
        exhaustive_items=True,
        semantic_terms=("加保", "增加基本保险金额", "新增附加险", "不可受理", "保全变更"),
        instruction=(
            "加保与保全变更：只抽取当前产品明确的增加基本保险金额、新增附加险、缴费频次或"
            "档次变更规则。保全文件写明‘不可受理’是明确的禁止事实，应使用"
            "absent_explicitly或带否定动作的present，而不是unknown。"
        ),
        preferred_document_terms=("保全规则", "条款"),
    ),
}


BUSINESS_PRIORITY_FIELD_IDS = tuple(_PROFILES)
FULL_MATERIAL_PROFILE_FIELD_IDS = frozenset(
    field_id
    for field_id, profile in (*_PROFILES.items(), *_RULE_PROFILES.items())
    if profile.scan_all_materials
)
RULE_FIELD_IDS = tuple(_RULE_PROFILES)


def field_extraction_profile(field_id: str) -> FieldExtractionProfile | None:
    return _PROFILES.get(field_id) or _RULE_PROFILES.get(field_id)


__all__ = [
    "BUSINESS_PRIORITY_FIELD_IDS",
    "FULL_MATERIAL_PROFILE_FIELD_IDS",
    "RULE_FIELD_IDS",
    "FieldExtractionProfile",
    "field_extraction_profile",
]
