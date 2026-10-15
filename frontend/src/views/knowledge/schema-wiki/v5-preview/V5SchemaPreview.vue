<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import {
  createV5PreviewClient,
  type V5CatalogIndex,
  type V5PreviewClient,
  type V5PreviewRequest,
  type V5SearchStreamHandlers,
  type V5SearchStreamMeta,
} from '../../../../api/schema-wiki/v5Preview.ts'
import {
  projectV5PreviewNavigation,
  type V5CandidatePreview,
  type V5EvidenceVerificationStatus,
  type V5PreviewField,
} from '../../../../api/schema-wiki/v5/v5PreviewContract.ts'
import type { V5ProviderTrialRun } from '../../../../api/schema-wiki/v5/v5ProviderTrialContract.ts'
import type {
  V5DynamicFieldAction,
  V5DynamicFieldDiff,
  V5DynamicFieldGapfillResponse,
} from '../../../../api/schema-wiki/v5/v5DynamicGapfillContract.ts'
import { parseV5FieldTable } from './v5FieldTable.ts'
import {
  buildV5ConceptIndex,
  type V5Concept,
  type V5ConceptInstance,
} from './v5Concepts.ts'
import type { V5SearchMatch, V5SearchResult } from '../../../../api/schema-wiki/v5/v5SearchContract.ts'
import { renderV5SearchMarkdown } from './v5SearchMarkdown.ts'

const props = withDefaults(defineProps<{ client?: V5PreviewClient }>(), {
  client: () => createV5PreviewClient(),
})

const catalog = ref<V5CatalogIndex | null>(null)
const previews = ref<V5CandidatePreview[]>([])
const providerRun = ref<V5ProviderTrialRun | null>(null)
const loadingCatalog = ref(true)
const running = ref(false)
const runningFieldAction = ref(false)
const errorMessage = ref('')
const dynamicResult = ref<V5DynamicFieldGapfillResponse | null>(null)
const selectedProductVersionId = ref('')
const selectedFieldId = ref('')
const conceptQuery = ref('')
const selectedConceptId = ref('product_short_name')
const searchQuery = ref('')
const searchLoading = ref(false)
const searchError = ref('')
const searchResult = ref<V5SearchResult | null>(null)
const activeTab = ref<'preview' | 'concepts' | 'qa'>('preview')
let activeSearchController: AbortController | null = null

const searchSuggestions = [
  '哪些产品有等待期？',
  '对比各产品的宽限期',
  '你是哪个模型？',
] as const

const form = reactive({
  mode: 'fixture' as 'fixture' | 'llm',
  insuranceClass: '',
  productDisplayName: '待抽取产品',
  productId: 'preview-product-1',
  productVersionId: 'preview-product-1@v1',
  sourceRevisionId: 'source-revision-1',
  sourceText: '',
})

const selectedSchema = computed(() => catalog.value?.schemas.find(
  schema => schema.insurance_class === form.insuranceClass,
) ?? null)
const navigation = computed(() => projectV5PreviewNavigation(previews.value))
const selectedPreview = computed(() => previews.value.find(
  preview => preview.product_version_id === selectedProductVersionId.value,
) ?? previews.value[0] ?? null)
const selectedField = computed(() => selectedPreview.value?.fields.find(
  field => field.field_id === selectedFieldId.value,
) ?? selectedPreview.value?.fields[0] ?? null)
const selectedFieldTable = computed(() => (
  selectedField.value ? parseV5FieldTable(selectedField.value) : null
))
const selectedFieldRemainderHtml = computed(() => (
  selectedFieldTable.value?.remainder ? renderV5SearchMarkdown(selectedFieldTable.value.remainder) : ''
))
const selectedFieldPreambleHtml = computed(() => (
  selectedFieldTable.value?.preamble ? renderV5SearchMarkdown(selectedFieldTable.value.preamble) : ''
))
const concepts = computed(() => buildV5ConceptIndex(previews.value))
const filteredConcepts = computed(() => {
  const query = conceptQuery.value.trim().toLocaleLowerCase()
  if (!query) return concepts.value
  return concepts.value.filter(concept => (
    concept.title.toLocaleLowerCase().includes(query)
    || concept.concept_id.toLocaleLowerCase().includes(query)
    || concept.category_display_name.toLocaleLowerCase().includes(query)
  ))
})
const selectedConcept = computed<V5Concept | null>(() => (
  filteredConcepts.value.find(concept => concept.concept_id === selectedConceptId.value)
    ?? filteredConcepts.value[0]
    ?? null
))
const selectedDynamicDiff = computed<V5DynamicFieldDiff | null>(() => (
  dynamicResult.value?.product_version_id === selectedPreview.value?.product_version_id
    ? dynamicResult.value.fields.find(field => field.field_id === selectedField.value?.field_id) ?? null
    : null
))
const fieldMetrics = computed(() => {
  const fields = selectedPreview.value?.fields ?? []
  return {
    total: fields.length,
    present: fields.filter(field => field.state === 'present').length,
    absent: fields.filter(field => field.state === 'absent_explicitly').length,
    unknown: fields.filter(field => field.state === 'unknown').length,
  }
})
const evidenceMetrics = computed(() => {
  const evidence = (selectedPreview.value?.fields ?? []).flatMap(field => field.evidence)
  return {
    total: evidence.length,
    verified: evidence.filter(item => item.verification_status === 'VERIFIED').length,
    normalized: evidence.filter(item => item.verification_status === 'NORMALIZED_MATCH').length,
    unresolved: evidence.filter(item => item.verification_status === 'UNRESOLVED').length,
    ambiguous: evidence.filter(item => item.verification_status === 'AMBIGUOUS').length,
  }
})
const providerDataCount = computed(() => providerRun.value?.products.filter(
  product => product.preview !== null,
).length ?? 0)
const providerReviewProducts = computed(() => providerRun.value?.products.filter(
  product => product.status === 'REVIEW_REQUIRED',
) ?? [])
const providerRepairProducts = computed(() => providerRun.value?.products.filter(
  product => product.attempts.length > 1,
) ?? [])
const providerFailures = computed(() => providerRun.value?.products.filter(
  product => product.status === 'FAILED',
) ?? [])
const searchAnswerHtml = computed(() => renderV5SearchMarkdown(
  searchResult.value?.answer ?? '',
  searchLoading.value,
))
const searchStatusLabel = computed(() => {
  if (searchLoading.value) return searchResult.value?.answer ? '正在生成回答' : '正在检索依据'
  return searchResult.value ? '已完成' : '等待提问'
})

const stateLabels: Record<V5PreviewField['state'], string> = {
  present: '已抽取',
  absent_explicitly: '原文明示无',
  unknown: '待补充',
}

const evidenceStatusLabels: Record<V5EvidenceVerificationStatus, string> = {
  VERIFIED: '已核验',
  NORMALIZED_MATCH: '归一化匹配',
  UNRESOLVED: '未定位',
  AMBIGUOUS: '多处匹配',
}
const dynamicFieldStatusLabels: Record<V5DynamicFieldDiff['status'], string> = {
  FILLED: '已补抽',
  CONFIRMED: '已复核',
  CONFLICT: '发现冲突',
  STILL_UNKNOWN: '仍待补充',
  UNCHANGED: '未变化',
}
const dynamicScopeLabels = {
  matched_snippets: '首轮候选片段',
  adjacent_pages: '相邻页面',
  all_material: '全材料页面',
} as const

function formatValue(value: V5PreviewField['value']): string {
  if (Array.isArray(value)) return value.join('、')
  return value === null ? '' : String(value)
}

function selectProduct(preview: V5CandidatePreview): void {
  selectedProductVersionId.value = preview.product_version_id
  selectedFieldId.value = preview.fields[0]?.field_id ?? ''
}

function selectField(preview: V5CandidatePreview, fieldId: string): void {
  selectedProductVersionId.value = preview.product_version_id
  selectedFieldId.value = fieldId
}

function selectConcept(concept: V5Concept): void {
  selectedConceptId.value = concept.concept_id
}

function openConceptInstance(instance: V5ConceptInstance): void {
  const preview = previews.value.find(item => item.product_version_id === instance.product_version_id)
  if (!preview) return
  selectProduct(preview)
  selectedFieldId.value = instance.field_id
  activeTab.value = 'preview'
}

function openSearchMatch(match: V5SearchMatch): void {
  const preview = previews.value.find(item => item.product_version_id === match.product_version_id)
  if (!preview) return
  selectProduct(preview)
  selectedFieldId.value = match.field_id
  activeTab.value = 'preview'
}

function updateSearchMeta(meta: V5SearchStreamMeta): void {
  searchResult.value = {
    contract: 'insurance-v5-search-response.v1',
    query: meta.query,
    provider: meta.provider,
    model: meta.model,
    answer: '',
    matches: meta.matches,
    provider_error: meta.provider_error,
  }
}

function appendSearchDelta(content: string): void {
  if (!searchResult.value) return
  searchResult.value = {
    ...searchResult.value,
    answer: searchResult.value.answer + content,
  }
}

function finishSearch(result: Pick<V5SearchResult, 'provider' | 'model' | 'provider_error'>): void {
  if (!searchResult.value) return
  searchResult.value = { ...searchResult.value, ...result }
}

function cancelSearch(): void {
  activeSearchController?.abort()
  activeSearchController = null
  searchLoading.value = false
}

function askSuggestedQuestion(question: string): void {
  searchQuery.value = question
  void submitSearch()
}

async function submitSearch(): Promise<void> {
  const query = searchQuery.value.trim()
  if (!query) {
    searchError.value = '请输入要搜索的产品、字段或规则'
    searchResult.value = null
    return
  }
  if (!props.client.searchStream && !props.client.search) {
    searchError.value = 'V5_SEARCH_NOT_CONFIGURED'
    return
  }
  activeSearchController?.abort()
  const controller = new AbortController()
  activeSearchController = controller
  searchLoading.value = true
  searchError.value = ''
  searchResult.value = null
  try {
    if (props.client.searchStream) {
      const handlers: V5SearchStreamHandlers = {
        onMeta: updateSearchMeta,
        onDelta: appendSearchDelta,
        onDone: finishSearch,
      }
      await props.client.searchStream(query, handlers, 20, controller.signal)
    } else if (props.client.search) {
      searchResult.value = await props.client.search(query, 20)
    }
  } catch (error) {
    if (!controller.signal.aborted) {
      searchResult.value = null
      searchError.value = error instanceof Error ? error.message : 'V5_SEARCH_FAILED'
    }
  } finally {
    if (activeSearchController === controller) {
      activeSearchController = null
      searchLoading.value = false
    }
  }
}

function clearPreviews(): void {
  cancelSearch()
  previews.value = []
  selectedProductVersionId.value = ''
  selectedFieldId.value = ''
  errorMessage.value = ''
  dynamicResult.value = null
  searchResult.value = null
  searchError.value = ''
}

async function runFieldAction(action: V5DynamicFieldAction): Promise<void> {
  const preview = selectedPreview.value
  const field = selectedField.value
  if (!preview || !field) return
  if (
    (action === 'gapfill' && field.state !== 'unknown')
    || (action === 'review' && field.state === 'unknown')
  ) {
    errorMessage.value = 'V5_DYNAMIC_FIELD_ACTION_INVALID'
    return
  }
  runningFieldAction.value = true
  errorMessage.value = ''
  try {
    const result = await props.client.runDynamicFieldGapfill({
      contract: 'insurance-v5-dynamic-field-gapfill-request.v1',
      product_version_id: preview.product_version_id,
      preview_sha256: preview.preview_sha256,
      action,
      field_ids: [field.field_id],
    })
    previews.value = previews.value.map(item => (
      item.product_version_id === result.product_version_id
        ? result.candidate_preview
        : item
    ))
    dynamicResult.value = result
    selectedProductVersionId.value = result.product_version_id
    selectedFieldId.value = field.field_id
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : 'V5_DYNAMIC_FIELD_ACTION_FAILED'
  } finally {
    runningFieldAction.value = false
  }
}

async function loadCatalog(): Promise<void> {
  loadingCatalog.value = true
  errorMessage.value = ''
  try {
    catalog.value = await props.client.getCatalog()
    form.insuranceClass = catalog.value.schemas[0]?.insurance_class ?? ''
    providerRun.value = await props.client.getProviderRun()
    const completed = providerRun.value?.products.flatMap(
      product => product.preview === null ? [] : [product.preview],
    ) ?? []
    if (completed.length) {
      previews.value = completed
      selectProduct(completed[0] as V5CandidatePreview)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'V5_CATALOG_LOAD_FAILED'
  } finally {
    loadingCatalog.value = false
  }
}

async function runPreview(): Promise<void> {
  const schema = selectedSchema.value
  if (!schema || !form.productDisplayName.trim() || !form.productId.trim()
    || !form.productVersionId.trim() || !form.sourceRevisionId.trim()) {
    errorMessage.value = 'PREVIEW_IDENTITY_REQUIRED'
    return
  }
  if (form.mode === 'llm' && !form.sourceText.trim()) {
    errorMessage.value = 'LLM_SOURCE_TEXT_REQUIRED'
    return
  }
  running.value = true
  errorMessage.value = ''
  const request: V5PreviewRequest = {
    source_revision_id: form.sourceRevisionId.trim(),
    catalog_id: 'insurance-product-schema-v5',
    schema_id: schema.schema_id,
    product_id: form.productId.trim(),
    product_version_id: form.productVersionId.trim(),
    product_display_name: form.productDisplayName.trim(),
    reviewed_insurance_class: schema.insurance_class,
    classification: null,
    source_text: form.sourceText,
  }
  try {
    const preview = await props.client.createPreview(form.mode, request)
    const existingIndex = previews.value.findIndex(
      item => item.product_version_id === preview.product_version_id,
    )
    if (existingIndex >= 0) {
      previews.value = previews.value.map((item, index) => index === existingIndex ? preview : item)
    } else {
      previews.value = [...previews.value, preview]
    }
    selectProduct(preview)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'V5_PREVIEW_FAILED'
  } finally {
    running.value = false
  }
}

watch(() => form.insuranceClass, insuranceClass => {
  if (!insuranceClass || form.productDisplayName !== '待抽取产品') return
  form.productDisplayName = `${insuranceClass}待抽取产品`
})

onMounted(loadCatalog)
onBeforeUnmount(cancelSearch)
</script>

<template>
  <section class="v5-preview" data-testid="v5-schema-preview">
    <header class="v5-preview__toolbar">
      <div class="v5-preview__heading">
        <div>
          <h2>V5 Schema 抽取预览</h2>
          <span v-if="catalog" class="v5-preview__catalog-id">{{ catalog.catalog_sha256.slice(0, 12) }}</span>
        </div>
        <span class="v5-preview__authority">非发布候选</span>
      </div>

      <div class="v5-preview__mode" role="group" aria-label="抽取模式">
        <button type="button" :class="{ active: form.mode === 'fixture' }" @click="form.mode = 'fixture'">
          Fixture
        </button>
        <button type="button" :class="{ active: form.mode === 'llm' }" @click="form.mode = 'llm'">
          Qwen / MiniMax
        </button>
      </div>

      <button
        type="button"
        class="v5-preview__clear"
        title="清空预览"
        aria-label="清空预览"
        :disabled="previews.length === 0"
        @click="clearPreviews"
      >
        <t-icon name="delete" />
      </button>
      <button
        type="button"
        class="v5-preview__run"
        data-testid="v5-run-preview"
        :disabled="running || loadingCatalog || !selectedSchema"
        @click="runPreview"
      >
        <t-icon name="play-circle" />
        {{ running ? '抽取中' : '生成预览' }}
      </button>
    </header>

    <nav class="v5-preview__tabs" aria-label="V5 工作区">
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'preview'"
        :class="{ active: activeTab === 'preview' }"
        data-testid="v5-preview-tab"
        @click="activeTab = 'preview'"
      >
        抽取预览
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'concepts'"
        :class="{ active: activeTab === 'concepts' }"
        data-testid="v5-concepts-tab"
        @click="activeTab = 'concepts'"
      >
        概念关系
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'qa'"
        :class="{ active: activeTab === 'qa' }"
        data-testid="v5-search-tab"
        @click="activeTab = 'qa'"
      >
        搜索问答
      </button>
    </nav>

    <div v-if="activeTab === 'preview'" class="v5-preview__tab-panel">

    <form class="v5-preview__form" @submit.prevent="runPreview">
      <label>
        <span>险种 Schema</span>
        <select v-model="form.insuranceClass" :disabled="loadingCatalog">
          <option
            v-for="schema in catalog?.schemas ?? []"
            :key="schema.schema_id"
            :value="schema.insurance_class"
          >
            {{ schema.insurance_class }} · {{ schema.field_count }} 字段
          </option>
        </select>
      </label>
      <label>
        <span>产品名称</span>
        <input v-model.trim="form.productDisplayName" type="text" />
      </label>
      <label>
        <span>产品 ID</span>
        <input v-model.trim="form.productId" type="text" />
      </label>
      <label>
        <span>产品版本</span>
        <input v-model.trim="form.productVersionId" type="text" />
      </label>
      <label>
        <span>来源版本</span>
        <input v-model.trim="form.sourceRevisionId" type="text" />
      </label>
      <label v-if="form.mode === 'llm'" class="v5-preview__source">
        <span>解析文本</span>
        <textarea v-model="form.sourceText" rows="5" />
      </label>
    </form>

    <section v-if="providerRun" class="v5-preview__provider-run" data-testid="v5-provider-run">
      <div>
        <strong>真实抽取</strong>
        <span>{{ providerRun.provider.model }}</span>
        <span>{{ providerRun.call_count }} 次调用</span>
        <span>{{ providerDataCount }}/{{ providerRun.products.length }} 款已有数据</span>
        <span v-if="providerRepairProducts.length">
          {{ providerRepairProducts.length }} 款已执行分类抽取/定向补抽
        </span>
        <span v-if="providerReviewProducts.length">
          {{ providerReviewProducts.length }} 款抽取完整性与证据待复核
        </span>
        <code>{{ providerRun.run_sha256.slice(0, 12) }}</code>
      </div>
      <ul v-if="providerFailures.length">
        <li v-for="product in providerFailures" :key="product.product_version_id">
          {{ product.product_display_name }} · {{ product.error_code }}
        </li>
      </ul>
      <ul v-if="providerReviewProducts.length" class="v5-preview__review-list">
        <li v-for="product in providerReviewProducts" :key="product.product_version_id">
          {{ product.product_display_name }} · 数据已保留，抽取完整性与证据待复核
        </li>
      </ul>
      <p data-testid="v5-completeness-notice">
        已有数据不代表全部抽全；字段填充数量不是抽取准确率。“待补充”需要核查原材料和抽取过程，不能直接理解为原文没有。
      </p>
    </section>

    <p v-if="errorMessage" class="v5-preview__error" role="alert">{{ errorMessage }}</p>

    <div v-if="previews.length" class="v5-preview__browser">
      <aside class="v5-preview__navigation">
        <section v-for="insurance in navigation" :key="insurance.insurance_class">
          <h3>{{ insurance.insurance_class }}</h3>
          <div v-for="product in insurance.products" :key="product.product_version_id">
            <button
              type="button"
              class="v5-preview__product"
              :class="{ active: selectedProductVersionId === product.product_version_id }"
              @click="selectProduct(product.preview)"
            >
              <span>{{ product.product_display_name }}</span>
              <small>{{ product.preview.fields.length }}</small>
            </button>
            <div v-if="selectedProductVersionId === product.product_version_id">
              <div v-for="category in product.categories" :key="category.category_id" class="v5-preview__category">
                <h4><span>{{ category.category_id }}</span>{{ category.display_name }}</h4>
                <button
                  v-for="field in category.fields"
                  :key="field.field_id"
                  type="button"
                  class="v5-preview__field-link"
                  :class="{ active: selectedFieldId === field.field_id }"
                  @click="selectField(product.preview, field.field_id)"
                >
                  <span class="v5-preview__state-dot" :data-state="field.state" />
                  <span>{{ field.display_name }}</span>
                  <small>{{ field.output_kind }}</small>
                </button>
              </div>
            </div>
          </div>
        </section>
      </aside>

      <main v-if="selectedPreview && selectedField" class="v5-preview__content">
        <div class="v5-preview__summary">
          <span>字段 <strong>{{ fieldMetrics.total }}</strong></span>
          <span>已抽取 <strong>{{ fieldMetrics.present }}</strong></span>
          <span>明示无 <strong>{{ fieldMetrics.absent }}</strong></span>
          <span>待补充 <strong>{{ fieldMetrics.unknown }}</strong></span>
          <span>Evidence <strong>{{ evidenceMetrics.total }}</strong></span>
          <span>已核验 <strong>{{ evidenceMetrics.verified }}</strong></span>
          <span>归一化 <strong>{{ evidenceMetrics.normalized }}</strong></span>
          <span>未定位 <strong>{{ evidenceMetrics.unresolved }}</strong></span>
          <span>多处匹配 <strong>{{ evidenceMetrics.ambiguous }}</strong></span>
        </div>

        <article class="v5-preview__field">
          <header>
            <div>
              <p>{{ selectedField.category_id }} · {{ selectedField.category_display_name }}</p>
              <h3>{{ selectedField.display_name }}</h3>
              <code>{{ selectedField.field_id }}</code>
            </div>
            <div class="v5-preview__field-actions">
              <span class="v5-preview__state" :data-state="selectedField.state">
                {{ stateLabels[selectedField.state] }}
              </span>
              <button
                v-if="selectedField.state === 'unknown'"
                type="button"
                data-testid="v5-field-gapfill"
                :disabled="runningFieldAction"
                @click="runFieldAction('gapfill')"
              >
                <t-icon name="search" />
                {{ runningFieldAction ? '处理中' : '补抽' }}
              </button>
              <button
                v-else
                type="button"
                data-testid="v5-field-review"
                :disabled="runningFieldAction"
                @click="runFieldAction('review')"
              >
                <t-icon name="check-circle" />
                {{ runningFieldAction ? '处理中' : '复核' }}
              </button>
            </div>
          </header>

          <div
            v-if="selectedDynamicDiff"
            class="v5-preview__dynamic-result"
            :data-status="selectedDynamicDiff.status"
          >
            <strong>{{ dynamicFieldStatusLabels[selectedDynamicDiff.status] }}</strong>
            <span v-if="selectedDynamicDiff.scope_used">
              {{ dynamicScopeLabels[selectedDynamicDiff.scope_used] }}
            </span>
            <span>{{ dynamicResult?.call_count ?? 0 }} 次调用</span>
            <code>{{ dynamicResult?.operation_id }}</code>
          </div>

          <dl class="v5-preview__metadata">
            <div>
              <dt>知识角色</dt>
              <dd><span :data-kind="selectedField.output_kind">{{ selectedField.knowledge_role }}</span></dd>
            </div>
            <div>
              <dt>形成方式</dt>
              <dd>{{ selectedField.formation_modes.join(' · ') }}</dd>
            </div>
            <div>
              <dt>产品版本</dt>
              <dd>{{ selectedPreview.product_version_id }}</dd>
            </div>
            <div>
              <dt>Schema</dt>
              <dd>{{ selectedPreview.schema_id }}</dd>
            </div>
          </dl>

          <section class="v5-preview__value">
            <h4>字段值</h4>
            <div v-if="selectedField.state === 'present' && selectedFieldTable" class="v5-preview__table-wrap">
              <div v-if="selectedFieldPreambleHtml" class="v5-preview__search-markdown" v-html="selectedFieldPreambleHtml" />
              <table class="v5-preview__table">
                <caption>{{ selectedFieldTable.caption }}</caption>
                <thead>
                  <tr>
                    <th v-for="column in selectedFieldTable.columns" :key="column" scope="col">{{ column }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(row, rowIndex) in selectedFieldTable.rows" :key="rowIndex">
                    <td v-for="(cell, cellIndex) in row" :key="`${rowIndex}-${cellIndex}`">{{ cell }}</td>
                  </tr>
                </tbody>
              </table>
              <div v-if="selectedFieldRemainderHtml" class="v5-preview__search-markdown" v-html="selectedFieldRemainderHtml" />
            </div>
            <p v-else-if="selectedField.state === 'present'">{{ formatValue(selectedField.value) }}</p>
            <p v-else class="v5-preview__empty">{{ stateLabels[selectedField.state] }}</p>
          </section>

          <section class="v5-preview__evidence">
            <h4>Evidence <span>{{ selectedField.evidence.length }}</span></h4>
            <ol v-if="selectedField.evidence.length">
              <li v-for="evidence in selectedField.evidence" :key="`${evidence.locator}:${evidence.quote}`">
                <div class="v5-preview__evidence-head">
                  <code>{{ evidence.locator }}</code>
                  <span
                    class="v5-preview__evidence-status"
                    :data-evidence-status="evidence.verification_status"
                  >
                    {{ evidenceStatusLabels[evidence.verification_status] }}
                  </span>
                </div>
                <blockquote>{{ evidence.quote }}</blockquote>
                <small v-if="evidence.verification_error">{{ evidence.verification_error }}</small>
              </li>
            </ol>
            <p v-else class="v5-preview__empty">无 Evidence</p>
          </section>
        </article>
      </main>
    </div>

    <div v-else class="v5-preview__empty-workspace">
      <p v-if="loadingCatalog">正在加载 V5 Schema…</p>
      <div v-else-if="catalog" class="v5-preview__schema-grid">
        <button
          v-for="schema in catalog.schemas"
          :key="schema.schema_id"
          type="button"
          :class="{ active: form.insuranceClass === schema.insurance_class }"
          @click="form.insuranceClass = schema.insurance_class"
        >
          <span>{{ schema.insurance_class }}</span>
          <strong>{{ schema.field_count }}</strong>
        </button>
      </div>
    </div>

    </div>

    <section v-else-if="activeTab === 'concepts'" class="v5-preview__concept-tab">
      <section v-if="concepts.length" class="v5-preview__concepts" data-testid="v5-concept-index">
        <header class="v5-preview__concepts-header">
          <div>
            <h3>跨产品概念</h3>
            <p>每个 Schema 字段都是一个概念；即使当前产品没有值，也保留实体关联并显示为空。</p>
          </div>
          <label>
            <span>查找概念</span>
            <input v-model.trim="conceptQuery" type="search" placeholder="产品简称、等待期…" />
          </label>
        </header>

        <div class="v5-preview__concept-browser">
          <aside class="v5-preview__concept-navigation">
            <button
              v-for="concept in filteredConcepts"
              :key="concept.concept_id"
              type="button"
              :class="{ active: selectedConcept?.concept_id === concept.concept_id }"
              @click="selectConcept(concept)"
            >
              <span>
                <strong>{{ concept.title }}</strong>
                <small>{{ concept.concept_id }}</small>
              </span>
              <em>{{ concept.related_product_count }}款</em>
            </button>
            <p v-if="filteredConcepts.length === 0" class="v5-preview__empty">没有匹配的概念</p>
          </aside>

          <div v-if="selectedConcept" class="v5-preview__concept-detail">
            <header>
              <div>
                <p>{{ selectedConcept.category_display_name }}</p>
                <h4>{{ selectedConcept.title }}</h4>
                <code>{{ selectedConcept.concept_id }}</code>
              </div>
              <span>{{ selectedConcept.related_product_count }} 个产品实体</span>
            </header>
            <p class="v5-preview__concept-hint">以下值来自对应产品字段；空值仍保留关系，可点击实体回到产品详情核对原文。</p>
            <div class="v5-preview__concept-table-wrap">
              <table class="v5-preview__concept-table">
                <thead>
                  <tr>
                    <th scope="col">险种</th>
                    <th scope="col">产品实体</th>
                    <th scope="col">字段值</th>
                    <th scope="col">状态</th>
                    <th scope="col">Evidence</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="instance in selectedConcept.instances" :key="instance.product_version_id">
                    <td>{{ instance.insurance_class }}</td>
                    <td>
                      <strong>{{ instance.product_display_name }}</strong>
                      <small>{{ instance.product_id }} · {{ instance.product_version_id }}</small>
                    </td>
                    <td class="v5-preview__concept-value">
                      {{ formatValue(instance.value) || '（空）' }}
                    </td>
                    <td>
                      <span class="v5-preview__concept-state" :data-state="instance.state">
                        {{ stateLabels[instance.state] }}
                      </span>
                    </td>
                    <td>{{ instance.evidence_count }}</td>
                    <td>
                      <button type="button" class="v5-preview__concept-open" @click="openConceptInstance(instance)">
                        查看实体
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>
      <div v-else class="v5-preview__empty-workspace">
        <p v-if="loadingCatalog">正在加载产品结果…</p>
        <p v-else>当前没有可展示的概念。</p>
      </div>
    </section>

    <section v-else class="v5-preview__qa-tab" data-testid="v5-qa-tab">
      <section v-if="previews.length" class="v5-preview__search" data-testid="v5-search">
        <header class="v5-preview__search-header">
          <div>
            <span class="v5-preview__search-kicker">产品知识库</span>
            <h3>搜索问答</h3>
            <p>针对 {{ previews.length }} 款已加载产品提问，回答会附带相关字段和 Evidence。</p>
          </div>
          <div class="v5-preview__search-header-meta">
            <span class="v5-preview__search-scope">仅使用当前抽取结果</span>
            <span class="v5-preview__search-status" :data-active="searchLoading">
              <i aria-hidden="true" />
              {{ searchStatusLabel }}
            </span>
            <span v-if="searchResult" class="v5-preview__search-provider" :data-provider="searchResult.provider">
              {{ searchResult.provider === 'bailian' ? `百炼 · ${searchResult.model ?? ''}` : '本地字段检索' }}
            </span>
          </div>
        </header>

        <form class="v5-preview__search-form" data-testid="v5-search-form" @submit.prevent="submitSearch">
          <div class="v5-preview__search-input-wrap">
            <t-icon name="search" />
            <input
              v-model.trim="searchQuery"
              type="search"
              placeholder="例如：e生保有哪些等待期规则？宽限期是多少？"
              aria-label="搜索产品知识"
            />
          </div>
          <div class="v5-preview__search-actions">
            <button
              v-if="searchLoading"
              type="button"
              class="v5-preview__search-stop"
              @click="cancelSearch"
            >
              停止
            </button>
            <button type="submit" :disabled="searchLoading">
              {{ searchLoading ? '回答中' : '提问' }}
            </button>
          </div>
        </form>
        <p class="v5-preview__search-hint">可以直接问自然语言问题，例如“哪些产品有等待期？”或“你是哪个模型？”</p>
        <div class="v5-preview__search-suggestions" aria-label="推荐问题">
          <span>试试：</span>
          <button
            v-for="suggestion in searchSuggestions"
            :key="suggestion"
            type="button"
            :disabled="searchLoading"
            @click="askSuggestedQuestion(suggestion)"
          >
            {{ suggestion }}
          </button>
        </div>
        <p v-if="searchError" class="v5-preview__search-error" role="alert">{{ searchError }}</p>

        <article v-if="searchResult" class="v5-preview__search-result">
          <header class="v5-preview__search-answer-header">
            <span class="v5-preview__search-avatar">答</span>
            <div>
              <strong>回答</strong>
              <small>{{ searchResult.provider === 'bailian' ? '百炼根据当前知识库生成' : '基于字段匹配生成' }}</small>
            </div>
          </header>
          <div
            class="v5-preview__search-answer"
            :class="{ 'is-streaming': searchLoading }"
            data-testid="v5-search-answer"
            aria-live="polite"
          >
            <div v-if="searchAnswerHtml" class="v5-preview__search-markdown" v-html="searchAnswerHtml" />
            <div v-else class="v5-preview__search-placeholder">
              <span class="v5-preview__search-spinner" aria-hidden="true" />
              正在整理检索结果…
            </div>
          </div>
          <p v-if="searchResult.provider_error" class="v5-preview__search-fallback">
            百炼暂不可用，已展示本地匹配结果。
          </p>
          <div v-if="searchResult.matches.length" class="v5-preview__search-table-wrap">
            <div class="v5-preview__search-sources-head">
              <strong>相关依据</strong>
              <span>{{ searchResult.matches.length }} 条字段命中</span>
            </div>
            <table class="v5-preview__search-table">
              <thead>
                <tr>
                  <th scope="col">产品</th>
                  <th scope="col">字段</th>
                  <th scope="col">字段值</th>
                  <th scope="col">Evidence</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="match in searchResult.matches" :key="`${match.product_version_id}:${match.field_id}`">
                  <td>
                    <strong>{{ match.product_display_name }}</strong>
                    <small>{{ match.insurance_class }} · {{ match.product_id }}</small>
                  </td>
                  <td>
                    <strong>{{ match.field_display_name }}</strong>
                    <small>{{ match.field_id }}</small>
                  </td>
                  <td class="v5-preview__search-value">{{ formatValue(match.value) }}</td>
                  <td>
                    <span>{{ match.evidence.length }} 条</span>
                    <small v-if="match.evidence[0]">{{ match.evidence[0].quote }}</small>
                  </td>
                  <td>
                    <button type="button" class="v5-preview__search-open" @click="openSearchMatch(match)">
                      查看字段
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </article>
      </section>
      <div v-else class="v5-preview__empty-workspace">
        <p v-if="loadingCatalog">正在加载产品结果…</p>
        <p v-else>当前没有可搜索的产品结果。</p>
      </div>
    </section>
  </section>
</template>

<style scoped>
.v5-preview { display: flex; flex-direction: column; height: 100%; min-height: 0; background: var(--td-bg-color-container); color: var(--td-text-color-primary); }
.v5-preview__toolbar { display: grid; grid-template-columns: minmax(220px, 1fr) auto 36px auto; gap: 10px; align-items: center; padding: 14px 20px; border-bottom: 1px solid var(--td-component-border); }
.v5-preview__heading { display: flex; align-items: center; gap: 12px; min-width: 0; }
.v5-preview__heading > div { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
.v5-preview__heading h2 { margin: 0; font-size: 17px; line-height: 24px; letter-spacing: 0; }
.v5-preview__catalog-id { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 11px; }
.v5-preview__authority { flex: none; padding: 3px 7px; border: 1px solid var(--td-warning-color-4); border-radius: 4px; background: var(--td-warning-color-1); color: var(--td-warning-color-8); font-size: 12px; }
.v5-preview__mode { display: grid; grid-template-columns: 1fr 1fr; padding: 2px; border-radius: 6px; background: var(--td-bg-color-secondarycontainer); }
.v5-preview__mode button { min-width: 88px; height: 30px; border: 0; border-radius: 4px; background: transparent; color: var(--td-text-color-secondary); cursor: pointer; }
.v5-preview__mode button.active { background: var(--td-bg-color-container); color: var(--td-text-color-primary); box-shadow: var(--td-shadow-1); }
.v5-preview__clear, .v5-preview__run { height: 34px; border-radius: 5px; cursor: pointer; }
.v5-preview__clear { width: 36px; border: 1px solid var(--td-component-border); background: transparent; color: var(--td-text-color-secondary); }
.v5-preview__run { display: inline-flex; align-items: center; gap: 6px; padding: 0 14px; border: 1px solid var(--td-brand-color); background: var(--td-brand-color); color: #fff; }
.v5-preview__clear:disabled, .v5-preview__run:disabled { cursor: not-allowed; opacity: .45; }
.v5-preview__tabs { display: flex; gap: 4px; padding: 0 20px; border-bottom: 1px solid var(--td-component-border); background: var(--td-bg-color-container); }
.v5-preview__tabs button { position: relative; padding: 11px 14px 10px; border: 0; background: transparent; color: var(--td-text-color-secondary); cursor: pointer; font-size: 13px; }
.v5-preview__tabs button.active { color: var(--td-brand-color); font-weight: 600; }
.v5-preview__tabs button.active::after { position: absolute; right: 10px; bottom: -1px; left: 10px; height: 2px; background: var(--td-brand-color); content: ''; }
.v5-preview__tab-panel, .v5-preview__concept-tab, .v5-preview__qa-tab { display: flex; flex-direction: column; flex: 1; min-height: 0; overflow: auto; }
.v5-preview__form { display: grid; grid-template-columns: minmax(180px, 1.2fr) repeat(4, minmax(140px, 1fr)); gap: 10px; padding: 12px 20px; border-bottom: 1px solid var(--td-component-border); background: var(--td-bg-color-secondarycontainer); }
.v5-preview__form label { display: grid; gap: 5px; min-width: 0; }
.v5-preview__form label > span { color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__form input, .v5-preview__form select, .v5-preview__form textarea { box-sizing: border-box; width: 100%; min-width: 0; border: 1px solid var(--td-component-border); border-radius: 5px; background: var(--td-bg-color-container); color: var(--td-text-color-primary); font: inherit; }
.v5-preview__form input, .v5-preview__form select { height: 34px; padding: 0 9px; }
.v5-preview__form textarea { padding: 9px; resize: vertical; line-height: 1.5; }
.v5-preview__source { grid-column: 1 / -1; }
.v5-preview__error { margin: 0; padding: 8px 20px; border-bottom: 1px solid var(--td-error-color-3); background: var(--td-error-color-1); color: var(--td-error-color-7); font-size: 13px; }
.v5-preview__provider-run { display: grid; gap: 6px; padding: 9px 20px; border-bottom: 1px solid var(--td-component-border); background: var(--td-success-color-1); color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__provider-run > div { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; }
.v5-preview__provider-run strong { color: var(--td-success-color-7); }
.v5-preview__provider-run code { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; }
.v5-preview__provider-run ul { display: flex; flex-wrap: wrap; gap: 8px 20px; margin: 0; padding: 0; color: var(--td-error-color-7); list-style: none; }
.v5-preview__provider-run .v5-preview__review-list { color: var(--td-warning-color-8); }
.v5-preview__browser { display: grid; grid-template-columns: 310px minmax(0, 1fr); flex: 1; min-height: 0; }
.v5-preview__navigation { overflow: auto; padding: 16px 12px 28px; border-right: 1px solid var(--td-component-border); }
.v5-preview__navigation h3 { margin: 8px 8px 6px; font-size: 13px; letter-spacing: 0; }
.v5-preview__product, .v5-preview__field-link { display: grid; width: 100%; border: 0; background: transparent; text-align: left; cursor: pointer; }
.v5-preview__product { grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; padding: 8px; border-radius: 5px; font-weight: 600; }
.v5-preview__product.active { background: var(--td-brand-color-light); color: var(--td-brand-color); }
.v5-preview__product span, .v5-preview__field-link span { min-width: 0; overflow-wrap: anywhere; }
.v5-preview__product small { color: var(--td-text-color-placeholder); }
.v5-preview__category { padding: 5px 0 8px 12px; }
.v5-preview__category h4 { display: flex; gap: 6px; margin: 8px 4px 4px; color: var(--td-text-color-secondary); font-size: 12px; font-weight: 500; letter-spacing: 0; }
.v5-preview__category h4 span { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; }
.v5-preview__field-link { grid-template-columns: 8px minmax(0, 1fr) auto; gap: 7px; align-items: center; padding: 6px 7px; border-radius: 4px; color: var(--td-text-color-secondary); font-size: 13px; }
.v5-preview__field-link.active { background: var(--td-bg-color-secondarycontainer-hover); color: var(--td-text-color-primary); }
.v5-preview__field-link small { color: var(--td-text-color-placeholder); font-size: 10px; }
.v5-preview__state-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--td-text-color-disabled); }
.v5-preview__state-dot[data-state='present'] { background: var(--td-success-color); }
.v5-preview__state-dot[data-state='absent_explicitly'] { background: var(--td-warning-color); }
.v5-preview__content { min-width: 0; overflow: auto; padding: 0 28px 40px; }
.v5-preview__summary { position: sticky; top: 0; z-index: 1; display: flex; flex-wrap: wrap; gap: 22px; margin: 0 -28px 28px; padding: 11px 28px; border-bottom: 1px solid var(--td-component-border); background: var(--td-bg-color-container); color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__summary strong { margin-left: 4px; color: var(--td-text-color-primary); }
.v5-preview__field { max-width: 920px; margin: 0 auto; }
.v5-preview__field > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; }
.v5-preview__field-actions { display: flex; align-items: center; gap: 8px; }
.v5-preview__field-actions button { display: inline-flex; align-items: center; gap: 5px; height: 30px; padding: 0 10px; border: 1px solid var(--td-brand-color); border-radius: 4px; background: var(--td-brand-color); color: #fff; cursor: pointer; }
.v5-preview__field-actions button:disabled { cursor: not-allowed; opacity: .45; }
.v5-preview__dynamic-result { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 18px; padding: 9px 12px; border-left: 3px solid var(--td-brand-color); background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__dynamic-result[data-status='CONFLICT'] { border-left-color: var(--td-warning-color); }
.v5-preview__dynamic-result strong { color: var(--td-text-color-primary); }
.v5-preview__dynamic-result code { margin-left: auto; }
.v5-preview__field header p { margin: 0 0 5px; color: var(--td-text-color-placeholder); font-size: 12px; }
.v5-preview__field h3 { margin: 0 0 5px; font-size: 24px; letter-spacing: 0; overflow-wrap: anywhere; }
.v5-preview__field code { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 12px; overflow-wrap: anywhere; }
.v5-preview__state { flex: none; padding: 5px 9px; border-radius: 4px; background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__state[data-state='present'] { background: var(--td-success-color-1); color: var(--td-success-color-7); }
.v5-preview__state[data-state='absent_explicitly'] { background: var(--td-warning-color-1); color: var(--td-warning-color-8); }
.v5-preview__metadata { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 28px 0; border-top: 1px solid var(--td-component-border); border-bottom: 1px solid var(--td-component-border); }
.v5-preview__metadata div { display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 12px; padding: 11px 0; }
.v5-preview__metadata div:nth-child(odd) { padding-right: 24px; }
.v5-preview__metadata dt { color: var(--td-text-color-placeholder); font-size: 12px; }
.v5-preview__metadata dd { min-width: 0; margin: 0; color: var(--td-text-color-secondary); overflow-wrap: anywhere; }
.v5-preview__metadata [data-kind] { display: inline-block; padding: 2px 6px; border-radius: 4px; background: var(--td-bg-color-secondarycontainer); }
.v5-preview__metadata [data-kind='Fact'] { border-left: 3px solid var(--td-brand-color); }
.v5-preview__metadata [data-kind='Relation'] { border-left: 3px solid var(--td-warning-color); }
.v5-preview__metadata [data-kind='Derived'] { border-left: 3px solid var(--td-success-color); }
.v5-preview__metadata [data-kind='Content'] { border-left: 3px solid var(--td-error-color-5); }
.v5-preview__value, .v5-preview__evidence { padding: 4px 0 22px; }
.v5-preview__value h4, .v5-preview__evidence h4 { margin: 0 0 10px; font-size: 13px; letter-spacing: 0; }
.v5-preview__value > p:not(.v5-preview__empty) { margin: 0; padding: 14px 16px; border-left: 3px solid var(--td-brand-color); background: var(--td-bg-color-secondarycontainer); white-space: pre-wrap; line-height: 1.65; overflow-wrap: anywhere; }
.v5-preview__table-wrap { overflow-x: auto; border-left: 3px solid var(--td-brand-color); background: var(--td-bg-color-secondarycontainer); }
.v5-preview__table { width: 100%; min-width: 680px; border-collapse: collapse; line-height: 1.45; }
.v5-preview__table caption { padding: 12px 14px 8px; color: var(--td-text-color-secondary); font-size: 12px; text-align: left; }
.v5-preview__table th, .v5-preview__table td { padding: 10px 12px; border: 1px solid var(--td-component-border); text-align: left; vertical-align: top; white-space: nowrap; }
.v5-preview__table th { background: var(--td-bg-color-secondarycontainer-hover); color: var(--td-text-color-primary); font-weight: 600; }
.v5-preview__table td { color: var(--td-text-color-secondary); }
.v5-preview__evidence h4 span { color: var(--td-text-color-placeholder); font-weight: 400; }
.v5-preview__evidence ol { display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; }
.v5-preview__evidence li { padding: 12px 14px; border: 1px solid var(--td-component-border); border-radius: 6px; }
.v5-preview__evidence-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.v5-preview__evidence-status { flex: none; padding: 2px 6px; border-radius: 4px; background: var(--td-success-color-1); color: var(--td-success-color-7); font-size: 11px; }
.v5-preview__evidence-status[data-evidence-status='NORMALIZED_MATCH'] { background: var(--td-brand-color-light); color: var(--td-brand-color); }
.v5-preview__evidence-status[data-evidence-status='UNRESOLVED'], .v5-preview__evidence-status[data-evidence-status='AMBIGUOUS'] { background: var(--td-warning-color-1); color: var(--td-warning-color-8); }
.v5-preview__evidence blockquote { margin: 8px 0 0; color: var(--td-text-color-secondary); line-height: 1.6; overflow-wrap: anywhere; }
.v5-preview__evidence li > small { display: block; margin-top: 8px; color: var(--td-warning-color-8); font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
.v5-preview__empty { margin: 0; color: var(--td-text-color-placeholder); }
.v5-preview__empty-workspace { display: grid; flex: 1; min-height: 0; place-items: center; overflow: auto; padding: 30px; color: var(--td-text-color-secondary); }
.v5-preview__schema-grid { display: grid; grid-template-columns: repeat(4, minmax(130px, 1fr)); width: min(760px, 100%); border-top: 1px solid var(--td-component-border); border-left: 1px solid var(--td-component-border); }
.v5-preview__schema-grid button { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 58px; padding: 10px 12px; border: 0; border-right: 1px solid var(--td-component-border); border-bottom: 1px solid var(--td-component-border); background: transparent; color: var(--td-text-color-primary); text-align: left; cursor: pointer; }
.v5-preview__schema-grid button.active { background: var(--td-brand-color-light); color: var(--td-brand-color); }
.v5-preview__schema-grid strong { color: var(--td-text-color-placeholder); font-size: 18px; }
.v5-preview__qa-tab { background: var(--td-bg-color-secondarycontainer); }
.v5-preview__search { display: grid; align-content: start; gap: 12px; width: min(1180px, calc(100% - 48px)); box-sizing: border-box; margin: 24px auto; padding: 24px; border: 1px solid var(--td-component-border); border-radius: 12px; background: var(--td-bg-color-container); box-shadow: 0 8px 28px rgb(35 56 85 / 8%); }
.v5-preview__qa-tab > .v5-preview__search { flex: 1; }
.v5-preview__search-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; }
.v5-preview__search-kicker { display: block; margin-bottom: 6px; color: var(--td-brand-color); font-size: 11px; font-weight: 600; letter-spacing: .08em; }
.v5-preview__search-header h3 { margin: 0; font-size: 22px; letter-spacing: 0; }
.v5-preview__search-header p { margin: 6px 0 0; color: var(--td-text-color-secondary); font-size: 13px; }
.v5-preview__search-header-meta { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 7px; }
.v5-preview__search-scope, .v5-preview__search-provider, .v5-preview__search-status { flex: none; padding: 5px 8px; border-radius: 999px; background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-size: 11px; }
.v5-preview__search-provider[data-provider='bailian'] { background: var(--td-success-color-1); color: var(--td-success-color-7); }
.v5-preview__search-status { display: inline-flex; align-items: center; gap: 5px; }
.v5-preview__search-status i { width: 6px; height: 6px; border-radius: 50%; background: var(--td-success-color); }
.v5-preview__search-status[data-active='true'] { background: var(--td-brand-color-light); color: var(--td-brand-color); }
.v5-preview__search-status[data-active='true'] i { background: var(--td-brand-color); animation: v5-search-pulse 1.1s ease-in-out infinite; }
.v5-preview__search-form { display: flex; gap: 10px; margin-top: 6px; }
.v5-preview__search-input-wrap { display: flex; flex: 1; align-items: center; min-width: 0; height: 44px; padding: 0 13px; border: 1px solid var(--td-component-border); border-radius: 7px; background: var(--td-bg-color-container); color: var(--td-text-color-placeholder); transition: border-color .15s, box-shadow .15s; }
.v5-preview__search-input-wrap:focus-within { border-color: var(--td-brand-color); box-shadow: 0 0 0 3px var(--td-brand-color-light); }
.v5-preview__search-input-wrap svg { flex: none; margin-right: 8px; }
.v5-preview__search-form input { box-sizing: border-box; width: 100%; min-width: 0; height: 40px; padding: 0; border: 0; outline: 0; background: transparent; color: var(--td-text-color-primary); font: inherit; }
.v5-preview__search-actions { display: flex; gap: 8px; }
.v5-preview__search-form button { display: inline-flex; align-items: center; justify-content: center; min-width: 76px; height: 44px; padding: 0 18px; border: 1px solid var(--td-brand-color); border-radius: 7px; background: var(--td-brand-color); color: #fff; cursor: pointer; font-weight: 600; }
.v5-preview__search-form button:disabled { cursor: not-allowed; opacity: .55; }
.v5-preview__search-form .v5-preview__search-stop { min-width: 58px; border-color: var(--td-component-border); background: var(--td-bg-color-container); color: var(--td-text-color-secondary); }
.v5-preview__search-hint { margin: -3px 0 0; color: var(--td-text-color-placeholder); font-size: 11px; }
.v5-preview__search-suggestions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; color: var(--td-text-color-placeholder); font-size: 11px; }
.v5-preview__search-suggestions button { padding: 5px 9px; border: 1px solid var(--td-component-border); border-radius: 999px; background: var(--td-bg-color-container); color: var(--td-text-color-secondary); cursor: pointer; font-size: 11px; }
.v5-preview__search-suggestions button:hover { border-color: var(--td-brand-color); color: var(--td-brand-color); }
.v5-preview__search-suggestions button:disabled { cursor: not-allowed; opacity: .55; }
.v5-preview__search-error { margin: 0; color: var(--td-error-color-7); font-size: 12px; }
.v5-preview__search-result { display: grid; gap: 10px; min-width: 0; margin-top: 8px; padding-top: 20px; border-top: 1px solid var(--td-component-border); }
.v5-preview__search-answer-header { display: flex; align-items: center; gap: 9px; }
.v5-preview__search-avatar { display: grid; width: 28px; height: 28px; place-items: center; border-radius: 8px; background: var(--td-brand-color); color: #fff; font-size: 13px; font-weight: 600; }
.v5-preview__search-answer-header strong, .v5-preview__search-answer-header small { display: block; }
.v5-preview__search-answer-header strong { font-size: 13px; }
.v5-preview__search-answer-header small { margin-top: 2px; color: var(--td-text-color-placeholder); font-size: 11px; }
.v5-preview__search-answer { position: relative; min-height: 44px; margin: 0; padding: 14px 16px; border: 1px solid var(--td-component-border); border-radius: 8px; background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-primary); line-height: 1.7; overflow: auto; }
.v5-preview__search-answer.is-streaming { border-color: var(--td-brand-color); box-shadow: 0 0 0 2px var(--td-brand-color-light); }
.v5-preview__search-answer.is-streaming::after { display: inline-block; width: 6px; height: 17px; margin-left: 4px; vertical-align: -3px; background: var(--td-brand-color); animation: v5-search-cursor .9s steps(1) infinite; content: ''; }
.v5-preview__search-markdown { min-width: 0; overflow-wrap: anywhere; }
.v5-preview__search-markdown :deep(p) { margin: 0 0 10px; }
.v5-preview__search-markdown :deep(p:last-child) { margin-bottom: 0; }
.v5-preview__search-markdown :deep(h1), .v5-preview__search-markdown :deep(h2), .v5-preview__search-markdown :deep(h3), .v5-preview__search-markdown :deep(h4) { margin: 16px 0 8px; line-height: 1.35; }
.v5-preview__search-markdown :deep(h1:first-child), .v5-preview__search-markdown :deep(h2:first-child), .v5-preview__search-markdown :deep(h3:first-child) { margin-top: 0; }
.v5-preview__search-markdown :deep(ul), .v5-preview__search-markdown :deep(ol) { margin: 7px 0 10px; padding-left: 22px; }
.v5-preview__search-markdown :deep(li) { margin: 4px 0; }
.v5-preview__search-markdown :deep(blockquote) { margin: 10px 0; padding: 6px 12px; border-left: 3px solid var(--td-brand-color); background: var(--td-bg-color-container); color: var(--td-text-color-secondary); }
.v5-preview__search-markdown :deep(table) { width: 100%; min-width: 620px; margin: 12px 0; border-collapse: collapse; background: var(--td-bg-color-container); font-size: 12px; }
.v5-preview__search-markdown :deep(th), .v5-preview__search-markdown :deep(td) { padding: 8px 10px; border: 1px solid var(--td-component-border); text-align: left; vertical-align: top; }
.v5-preview__search-markdown :deep(th) { background: var(--td-bg-color-secondarycontainer-hover); color: var(--td-text-color-secondary); font-weight: 600; }
.v5-preview__search-markdown :deep(pre) { margin: 10px 0; padding: 12px; border-radius: 6px; background: var(--td-gray-color-14); color: var(--td-gray-color-2); overflow: auto; }
.v5-preview__search-markdown :deep(code:not(pre code)) { padding: 2px 4px; border-radius: 3px; background: var(--td-bg-color-container); color: var(--td-brand-color); font-family: ui-monospace, monospace; font-size: .92em; }
.v5-preview__search-placeholder { display: flex; align-items: center; gap: 8px; color: var(--td-text-color-placeholder); }
.v5-preview__search-spinner { width: 12px; height: 12px; border: 2px solid var(--td-brand-color-light); border-top-color: var(--td-brand-color); border-radius: 50%; animation: v5-search-spin .8s linear infinite; }
.v5-preview__search-fallback { margin: 0; color: var(--td-warning-color-8); font-size: 11px; }
.v5-preview__search-table-wrap { max-height: min(420px, 45vh); overflow: auto; border: 1px solid var(--td-component-border); border-radius: 8px; }
.v5-preview__search-sources-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__search-sources-head span { color: var(--td-text-color-placeholder); font-size: 11px; }
.v5-preview__search-table { width: 100%; min-width: 760px; border-collapse: collapse; background: var(--td-bg-color-container); font-size: 12px; }
.v5-preview__search-table th, .v5-preview__search-table td { padding: 8px 9px; border: 1px solid var(--td-component-border); text-align: left; vertical-align: top; }
.v5-preview__search-table th { background: var(--td-bg-color-secondarycontainer-hover); color: var(--td-text-color-secondary); font-weight: 600; }
.v5-preview__search-table td > strong, .v5-preview__search-table td > small { display: block; }
.v5-preview__search-table td > small { margin-top: 2px; color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 10px; overflow-wrap: anywhere; }
.v5-preview__search-value { max-width: 320px; white-space: pre-wrap; overflow-wrap: anywhere; }
.v5-preview__search-open { padding: 4px 8px; border: 1px solid var(--td-brand-color); border-radius: 4px; background: transparent; color: var(--td-brand-color); cursor: pointer; font-size: 11px; }
.v5-preview__concept-tab { padding: 20px 24px 24px; background: var(--td-bg-color-secondarycontainer); }
.v5-preview__concepts { display: grid; grid-template-rows: auto minmax(0, 1fr); gap: 14px; flex: 1; min-height: 0; box-sizing: border-box; width: 100%; padding: 20px; border: 1px solid var(--td-component-border); border-radius: 12px; background: var(--td-bg-color-container); box-shadow: 0 8px 28px rgb(35 56 85 / 7%); }
.v5-preview__concepts-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; }
.v5-preview__concepts-header h3 { margin: 0; font-size: 16px; }
.v5-preview__concepts-header p { margin: 4px 0 0; color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__concepts-header label { display: grid; gap: 4px; width: min(260px, 35%); }
.v5-preview__concepts-header label span { color: var(--td-text-color-secondary); font-size: 11px; }
.v5-preview__concepts-header input { box-sizing: border-box; width: 100%; height: 30px; padding: 0 9px; border: 1px solid var(--td-component-border); border-radius: 5px; background: var(--td-bg-color-container); color: var(--td-text-color-primary); font: inherit; }
.v5-preview__concept-browser { display: grid; grid-template-columns: minmax(230px, 27%) minmax(0, 1fr); flex: 1; min-height: 0; height: 100%; border: 1px solid var(--td-component-border); border-radius: 8px; overflow: hidden; }
.v5-preview__concept-navigation { min-height: 0; overflow: auto; padding: 8px; border-right: 1px solid var(--td-component-border); background: var(--td-bg-color-secondarycontainer); }
.v5-preview__concept-navigation button { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; padding: 8px; border: 0; border-radius: 4px; background: transparent; color: var(--td-text-color-primary); text-align: left; cursor: pointer; }
.v5-preview__concept-navigation button.active { background: var(--td-brand-color-light); color: var(--td-brand-color); }
.v5-preview__concept-navigation button > span { display: grid; min-width: 0; gap: 2px; }
.v5-preview__concept-navigation strong { overflow-wrap: anywhere; font-size: 13px; }
.v5-preview__concept-navigation small { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 10px; overflow-wrap: anywhere; }
.v5-preview__concept-navigation em { flex: none; color: var(--td-text-color-secondary); font-size: 11px; font-style: normal; }
.v5-preview__concept-detail { min-width: 0; min-height: 0; padding: 18px 20px; overflow: auto; }
.v5-preview__concept-detail > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
.v5-preview__concept-detail > header p { margin: 0 0 3px; color: var(--td-text-color-placeholder); font-size: 11px; }
.v5-preview__concept-detail h4 { margin: 0 0 3px; font-size: 16px; }
.v5-preview__concept-detail code { color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 11px; }
.v5-preview__concept-detail > header > span { flex: none; padding: 4px 7px; border-radius: 4px; background: var(--td-success-color-1); color: var(--td-success-color-7); font-size: 11px; }
.v5-preview__concept-hint { margin: 8px 0 10px; color: var(--td-text-color-secondary); font-size: 12px; }
.v5-preview__concept-table-wrap { overflow-x: auto; }
.v5-preview__concept-table { width: 100%; min-width: 690px; border-collapse: collapse; font-size: 12px; }
.v5-preview__concept-table th, .v5-preview__concept-table td { padding: 8px 9px; border: 1px solid var(--td-component-border); text-align: left; vertical-align: top; }
.v5-preview__concept-table th { background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-weight: 600; }
.v5-preview__concept-table td > strong, .v5-preview__concept-table td > small { display: block; }
.v5-preview__concept-table td > small { margin-top: 2px; color: var(--td-text-color-placeholder); font-family: ui-monospace, monospace; font-size: 10px; }
.v5-preview__concept-value { max-width: 360px; white-space: pre-wrap; overflow-wrap: anywhere; }
.v5-preview__concept-state { display: inline-block; padding: 3px 6px; border-radius: 4px; background: var(--td-bg-color-secondarycontainer); color: var(--td-text-color-secondary); font-size: 11px; white-space: nowrap; }
.v5-preview__concept-state[data-state='present'] { background: var(--td-success-color-1); color: var(--td-success-color-7); }
.v5-preview__concept-state[data-state='absent_explicitly'] { background: var(--td-warning-color-1); color: var(--td-warning-color-8); }
.v5-preview__concept-open { padding: 4px 8px; border: 1px solid var(--td-brand-color); border-radius: 4px; background: transparent; color: var(--td-brand-color); cursor: pointer; font-size: 11px; }
@keyframes v5-search-pulse {
  0%, 100% { opacity: .45; }
  50% { opacity: 1; }
}
@keyframes v5-search-cursor {
  0%, 45% { opacity: 1; }
  46%, 100% { opacity: 0; }
}
@keyframes v5-search-spin {
  to { transform: rotate(360deg); }
}
@media (max-width: 1100px) {
  .v5-preview__form { grid-template-columns: repeat(3, minmax(140px, 1fr)); }
  .v5-preview__browser { grid-template-columns: 270px minmax(0, 1fr); }
}
@media (max-width: 760px) {
  .v5-preview__toolbar { grid-template-columns: minmax(0, 1fr) 36px auto; }
  .v5-preview__mode { grid-column: 1 / -1; grid-row: 2; }
  .v5-preview__form { grid-template-columns: 1fr 1fr; max-height: 250px; overflow: auto; }
  .v5-preview__browser { grid-template-columns: 1fr; }
  .v5-preview__navigation { max-height: 42vh; border-right: 0; border-bottom: 1px solid var(--td-component-border); }
  .v5-preview__search-header { align-items: stretch; flex-direction: column; }
  .v5-preview__search { width: calc(100% - 24px); margin: 12px auto; padding: 16px; }
  .v5-preview__search-header-meta { justify-content: flex-start; }
  .v5-preview__search-form { flex-direction: column; }
  .v5-preview__search-actions, .v5-preview__search-form button { width: 100%; }
  .v5-preview__search-actions button { flex: 1; }
  .v5-preview__concept-tab { padding: 12px; }
  .v5-preview__concepts-header { align-items: stretch; flex-direction: column; }
  .v5-preview__concepts-header label { width: 100%; }
  .v5-preview__concepts { padding: 14px; }
  .v5-preview__concept-browser { grid-template-columns: 1fr; grid-template-rows: minmax(180px, 38%) minmax(0, 1fr); }
  .v5-preview__concept-navigation { max-height: none; border-right: 0; border-bottom: 1px solid var(--td-component-border); }
  .v5-preview__metadata { grid-template-columns: 1fr; }
  .v5-preview__metadata div:nth-child(odd) { padding-right: 0; }
  .v5-preview__schema-grid { grid-template-columns: repeat(2, minmax(120px, 1fr)); }
}
</style>
