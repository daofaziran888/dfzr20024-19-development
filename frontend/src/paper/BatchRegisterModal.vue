<template>
  <div class="modal-backdrop" data-testid="batch-modal" @click.self="onBackdropClick">
    <form class="modal batch-modal" @submit.prevent="submit">
      <header class="batch-modal-head">
        <div>
          <h3>批量抽检登记（同册多页一次提交）</h3>
          <p class="batch-sub">
            多选本册页号，逐页填写 pH 与失败处、有效读数；提交后形成抽检批次与抽检移送单，
            各页检测记录可在批次中展开。
          </p>
        </div>
        <button class="btn ghost" type="button" data-testid="batch-close-x" @click="close">×</button>
      </header>

      <div class="batch-meta">
        <label class="meta-field">
          <span>古籍编号（同册）</span>
          <input
            v-model="bookId"
            list="confirmed-book-options"
            data-testid="batch-book"
            placeholder="如 BK-0001"
            required
          />
          <datalist id="confirmed-book-options">
            <option v-for="book in books" :key="book.id" :value="book.馆藏编号">
              {{ book.书名 }}
            </option>
          </datalist>
        </label>
        <label class="meta-field meta-wide">
          <span>检测员</span>
          <input v-model="inspector" data-testid="batch-inspector" placeholder="检测员姓名" />
        </label>
        <label class="meta-field meta-wide">
          <span>批次号（断线补录沿用）</span>
          <input v-model="batchNo" data-testid="batch-no" readonly class="readonly-input" />
        </label>
        <label class="meta-field meta-full">
          <span>批次备注</span>
          <input v-model="remark" data-testid="batch-remark" placeholder="如：十月第一轮同册抽检" />
        </label>
      </div>

      <div class="page-picker">
        <span class="picker-label">多选本册页号：</span>
        <input
          v-model="bulkPages"
          data-testid="batch-page-bulk"
          placeholder="输入页号，用逗号/空格分隔，如 1,3,5"
          @keydown.enter.prevent="addBulkPages"
        />
        <button class="btn" type="button" data-testid="batch-add-pages" @click="addBulkPages">
          加入页号
        </button>
        <button class="btn ghost" type="button" data-testid="batch-add-blank" @click="addBlank">
          ＋ 空白页
        </button>
        <button
          v-if="!resumeBatch"
          class="btn ghost demo-btn"
          type="button"
          data-testid="batch-fill-demo"
          @click="fillDemo"
        >
          填入 BK-0001 演示（1/3/5）
        </button>
      </div>

      <div v-if="formError" class="batch-error" role="alert" data-testid="batch-form-error">
        {{ formError }}
      </div>

      <!-- 提交结果：逐页保留办理结果与待纠正原因 -->
      <div v-if="result" class="batch-result" data-testid="batch-result">
        <p class="result-summary" :class="{ bad: !result.ok }">{{ result.message }}</p>
        <table class="data-table result-table">
          <thead>
            <tr><th>页号</th><th>登记结果</th><th>检测记录编号</th><th>说明 / 待纠正原因</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="r in result.results"
              :key="`${r.page}-${r.record_id ?? 'x'}`"
              :data-testid="`batch-result-page-${r.page}`"
              :data-ok="String(r.ok)"
            >
              <td>第{{ r.page || '?' }}页</td>
              <td>
                <span class="badge" :class="r.ok ? 'badge-ok' : 'badge-warn'">
                  {{ r.ok ? (r.skipped ? '已登记·沿用原编号' : '登记成功') : '待纠正' }}
                </span>
                <span v-if="r.level" class="level-tag" :class="levelClass(r.level)">{{ r.level }}</span>
              </td>
              <td>{{ r.record_id ? `#${r.record_id}` : '—' }}</td>
              <td :class="{ 'reason-cell': !r.ok }">{{ r.reason || r.message }}</td>
            </tr>
          </tbody>
        </table>
        <div class="result-actions">
          <button
            v-if="result.failed_count > 0"
            class="btn primary"
            type="button"
            data-testid="batch-fix-failed"
            @click="fixFailedPages"
          >
            补录 {{ result.failed_count }} 个未成功页（成功页编号不变）
          </button>
          <button class="btn" type="button" data-testid="batch-result-close" @click="close">
            关闭并刷新列表
          </button>
        </div>
      </div>

      <template v-else>
        <div class="draft-list">
          <article
            v-for="(draft, index) in drafts"
            :key="index"
            class="page-card"
            :data-testid="`batch-page-card-${index}`"
          >
            <header class="page-card-head">
              <label class="page-no-field">
                <span>页号 *</span>
                <input
                  v-model="draft.page"
                  :data-testid="`batch-page-no-${index}`"
                  placeholder="如 1 / 第3页"
                />
              </label>
              <label class="ph-field">
                <span>pH 值（0-14）*</span>
                <input
                  v-model="draft.pH值"
                  :data-testid="`batch-ph-${index}`"
                  inputmode="decimal"
                  placeholder="0-14，如 3.2 / 7.0 / 15"
                />
              </label>
              <span class="ph-hint" :class="phHint(draft.pH值).tone" data-testid="batch-ph-hint">
                {{ phHint(draft.pH值).text }}
              </span>
              <button
                class="link danger-link"
                type="button"
                :data-testid="`batch-remove-${index}`"
                @click="removeDraft(index)"
              >
                移除该页
              </button>
            </header>
            <div class="page-grid">
              <label>
                <span>纤维成分</span>
                <input v-model="draft.纤维成分" :data-testid="`batch-fiber-${index}`" />
              </label>
              <label>
                <span>墨迹状态</span>
                <input v-model="draft.墨迹状态" :data-testid="`batch-ink-${index}`" />
              </label>
              <label>
                <span>虫蛀程度</span>
                <input v-model="draft.虫蛀程度" :data-testid="`batch-worm-${index}`" />
              </label>
              <label>
                <span>有效读数</span>
                <input
                  v-model="draft.有效读数"
                  :data-testid="`batch-reading-${index}`"
                  placeholder="仪器/测点/复测等有效读数"
                />
              </label>
              <label class="full">
                <span>失败处（逐条说明）</span>
                <textarea
                  v-model="draft.失败处"
                  rows="2"
                  :data-testid="`batch-failure-${index}`"
                  placeholder="该页具体失败位置与现象，如页边严重酸化、脆化掉渣"
                ></textarea>
              </label>
            </div>
          </article>
          <p v-if="!drafts.length" class="empty-state">尚未选择页号，请先在上方加入本册页号。</p>
        </div>

        <footer class="modal-actions">
          <span class="submit-hint">
            共 {{ drafts.length }} 个页号；非法 pH 仅驳回对应页，其余页照常登记
          </span>
          <div class="page-actions">
            <button class="btn" type="button" @click="close">取消</button>
            <button
              class="btn primary"
              type="submit"
              data-testid="batch-submit"
              :disabled="submitting || !drafts.length"
            >
              {{ submitting ? '提交中…' : `一次提交 ${drafts.length} 页抽检` }}
            </button>
          </div>
        </footer>
      </template>
    </form>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  demoDrafts,
  emptyDraft,
  makeBatchNo,
  phHint,
  samplingApi,
  type BatchDoc,
  type BatchPageDraft,
  type BatchSubmitResponse,
  type BookOption,
} from '@/paper/sampling-api'
import { bumpSampling } from '@/paper/sampling-bus'

const props = defineProps<{ resumeBatch?: BatchDoc | null }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'submitted'): void }>()

const bookId = ref(props.resumeBatch?.book_id ?? 'BK-0001')
const inspector = ref(props.resumeBatch?.inspector ?? '赵明辉')
const remark = ref(props.resumeBatch?.remark ?? '')
const batchNo = ref(props.resumeBatch?.batch_no ?? makeBatchNo())
const bulkPages = ref('')
const drafts = ref<BatchPageDraft[]>([])
const books = ref<BookOption[]>([])
const submitting = ref(false)
const formError = ref('')
const result = ref<BatchSubmitResponse | null>(null)

onMounted(async () => {
  try {
    const snap = await samplingApi.confirmedBooks()
    books.value = snap.items ?? []
  } catch {
    books.value = []
  }
  if (props.resumeBatch) {
    // 补录模式：只带出仍未成功（待纠正/撤回）的页及其上次填写内容。
    drafts.value = props.resumeBatch.items
      .filter((item) => item.state !== '已登记')
      .map((item) => ({
        page: item.page,
        pH值: item.last_payload?.pH值 ?? '',
        纤维成分: item.last_payload?.纤维成分 ?? '',
        墨迹状态: item.last_payload?.墨迹状态 ?? '',
        虫蛀程度: item.last_payload?.虫蛀程度 ?? '',
        失败处: item.last_payload?.失败处 ?? '',
        有效读数: item.last_payload?.有效读数 ?? '',
      }))
    if (!drafts.value.length) drafts.value = [emptyDraft()]
  } else {
    drafts.value = [emptyDraft('1')]
  }
})

function pageKey(raw: string): string {
  const text = raw.trim().replace(/^第/, '').replace(/页$/, '').trim()
  return /^\d+$/.test(text) ? String(Number(text)) : text
}

function addBulkPages() {
  const tokens = bulkPages.value.split(/[,，\s、;；]+/).filter(Boolean)
  const existing = new Set(drafts.value.map((d) => pageKey(d.page)))
  for (const token of tokens) {
    const key = pageKey(token)
    if (!key || existing.has(key)) continue
    drafts.value.push(emptyDraft(key))
    existing.add(key)
  }
  bulkPages.value = ''
}

function addBlank() {
  drafts.value.push(emptyDraft())
}

function removeDraft(index: number) {
  drafts.value.splice(index, 1)
}

function fillDemo() {
  drafts.value = demoDrafts()
  bookId.value = 'BK-0001'
}

function levelClass(level?: string): string {
  if (level === '严重酸化') return 'level-bad'
  if (level === '酸化') return 'level-warn'
  if (level === '正常') return 'level-ok'
  return 'level-muted'
}

function close() {
  emit('close')
}

function onBackdropClick(event: MouseEvent) {
  if (event.target === event.currentTarget) close()
}

async function submit() {
  formError.value = ''
  if (!bookId.value.trim()) {
    formError.value = '请选择或填写古籍编号（同册）。'
    return
  }
  const normalized = drafts.value
    .map((d) => ({ ...d, page: pageKey(d.page) }))
    .filter((d) => d.page !== '' || d.pH值 !== '')
  if (!normalized.length) {
    formError.value = '请至少添加一个页号并填写检测数据。'
    return
  }
  const pageSeen = new Set<string>()
  for (const draft of normalized) {
    if (!draft.page) {
      formError.value = '存在未填写页号的条目，请补全或移除。'
      return
    }
    if (pageSeen.has(draft.page)) {
      formError.value = `页号「${draft.page}」重复，请每页只登记一条。`
      return
    }
    pageSeen.add(draft.page)
  }

  submitting.value = true
  try {
    const response = await samplingApi.submitBatch({
      batch_no: batchNo.value.trim(),
      book_id: bookId.value.trim(),
      inspector: inspector.value.trim(),
      remark: remark.value.trim(),
      items: normalized,
    })
    result.value = response
    if (response.success_count > 0) {
      bumpSampling()
      emit('submitted')
    }
    if (!response.ok && response.results.length === 0) {
      formError.value = response.message
    }
  } catch (error) {
    formError.value = error instanceof Error ? error.message : '批量提交失败'
  } finally {
    submitting.value = false
  }
}

function fixFailedPages() {
  if (!result.value) return
  const failedPages = new Set(
    result.value.results.filter((r) => !r.ok).map((r) => pageKey(r.page)),
  )
  const byPage = new Map(drafts.value.map((d) => [pageKey(d.page), d]))
  const next: BatchPageDraft[] = []
  for (const key of failedPages) {
    const draft = byPage.get(key)
    next.push(draft ? { ...draft, page: key } : emptyDraft(key))
  }
  drafts.value = next.length ? next : drafts.value
  batchNo.value = result.value.batch_no
  result.value = null
}
</script>

<style scoped>
.batch-modal {
  width: min(1020px, 100%);
  padding: 22px 24px;
}
.batch-modal-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.batch-modal-head h3 { margin: 0 0 6px; font-size: 19px; }
.batch-sub { margin: 0; color: var(--muted); font-size: 12.5px; line-height: 1.6; }
.batch-modal-head .btn { min-height: auto; padding: 2px 10px; font-size: 20px; line-height: 1; }
.batch-meta {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1.4fr;
  gap: 10px 14px;
  margin: 16px 0 12px;
}
.meta-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.meta-field.meta-full { grid-column: 1 / -1; }
.meta-field input { font: inherit; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; }
.readonly-input { background: #f1f5f2; color: #344e40; font-family: 'IBM Plex Mono', monospace; font-size: 12px; }
.page-picker {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  background: #f4f7f4;
  border: 1px dashed var(--border);
  border-radius: 8px;
  margin-bottom: 14px;
}
.picker-label { font-size: 13px; font-weight: 600; color: #344e40; }
.page-picker input {
  flex: 1;
  min-width: 200px;
  font: inherit;
  padding: 8px 10px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
}
.demo-btn { color: #8a5a17; border-color: #d9b98a; }
.batch-error {
  background: #fef3f2;
  border: 1px solid #f2b8b5;
  color: #b42318;
  border-radius: 8px;
  padding: 9px 12px;
  font-size: 13px;
  margin-bottom: 12px;
}
.draft-list { display: flex; flex-direction: column; gap: 12px; max-height: 46vh; overflow-y: auto; padding-right: 4px; }
.page-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  background: #fff;
}
.page-card-head {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.page-no-field { width: 130px; display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.ph-field { width: 150px; display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.page-no-field input, .ph-field input, .page-grid input, .page-grid textarea {
  font: inherit;
  padding: 7px 9px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  width: 100%;
}
.ph-hint { font-size: 12px; padding: 6px 10px; border-radius: 999px; margin-bottom: 1px; white-space: nowrap; }
.ph-hint.ok { background: #e7f4e8; color: #1d6b32; }
.ph-hint.warn { background: #fdf0dd; color: #9a5b06; }
.ph-hint.bad { background: #fde7e5; color: #b42318; font-weight: 600; }
.ph-hint.muted { background: #eef2ef; color: var(--muted); }
.danger-link { color: #b42318; margin-left: auto; }
.page-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
}
.page-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.page-grid label.full { grid-column: 1 / -1; }
.page-grid textarea { resize: vertical; }
.modal-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.submit-hint { font-size: 12px; color: var(--muted); }
.batch-result { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fbfdfb; }
.result-summary { margin: 0 0 10px; font-size: 13.5px; font-weight: 600; color: #1d6b32; line-height: 1.6; }
.result-summary.bad { color: #b42318; }
.result-table { font-size: 12.5px; }
.result-table td { vertical-align: top; }
.reason-cell { color: #b42318; }
.result-actions { display: flex; gap: 10px; margin-top: 12px; flex-wrap: wrap; }
.badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
}
.badge-ok { background: #e7f4e8; color: #1d6b32; }
.badge-warn { background: #fde7e5; color: #b42318; }
.level-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 12px;
}
.level-bad { background: #fde7e5; color: #b42318; font-weight: 700; }
.level-warn { background: #fdf0dd; color: #9a5b06; }
.level-ok { background: #e7f4e8; color: #1d6b32; }
.level-muted { background: #eef2ef; color: var(--muted); }
@media (max-width: 720px) {
  .batch-meta { grid-template-columns: 1fr; }
  .page-grid { grid-template-columns: 1fr; }
  .danger-link { margin-left: 0; }
}
</style>
