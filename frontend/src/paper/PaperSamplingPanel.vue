<template>
  <section class="sampling-panel" data-testid="paper-sampling-panel">
    <div class="sampling-head">
      <div>
        <h3 class="sampling-title">批量抽检 · 抽检移送单</h3>
        <p class="sampling-desc">
          检测员按本册页号多选批量登记，一次提交整组抽检并形成移送单；可展开各份纸页检测记录。
          修复师在移送列表领取具体异常页并逐页办理，撤回冲突单独接续或重新核对。
        </p>
      </div>
      <div class="sampling-actions">
        <button class="btn primary" type="button" data-testid="batch-open" @click="openNewBatch">
          批量抽检登记
        </button>
        <button class="btn" type="button" data-testid="apply-open" @click="openApply">
          新建移送申请
        </button>
        <button class="btn ghost" type="button" data-testid="sampling-refresh" @click="reload">
          刷新
        </button>
      </div>
    </div>

    <div class="sampling-chips">
      <span class="chip" data-testid="chip-batches">抽检批次 <strong>{{ batches.length }}</strong></span>
      <span class="chip chip-warn" data-testid="chip-correct">待纠正页 <strong>{{ correctCount }}</strong></span>
      <span class="chip" data-testid="chip-claim">待领取移送单 <strong>{{ pendingClaimCount }}</strong></span>
      <span class="chip chip-bad" data-testid="chip-conflict">撤回冲突页 <strong>{{ conflictCount }}</strong></span>
      <span class="chip chip-ok" data-testid="chip-done">已完成移送单 <strong>{{ doneTransferCount }}</strong></span>
    </div>

    <p v-if="error" class="sampling-error" role="alert" data-testid="sampling-error">{{ error }}</p>
    <p v-if="loading" class="sampling-loading" role="status">正在读取批量抽检数据…</p>

    <!-- 抽检批次 -->
    <h4 class="block-title">抽检批次（含各页检测记录）</h4>
    <div class="table-scroll">
      <table class="data-table sampling-table">
        <thead>
          <tr>
            <th>批次号</th>
            <th>古籍</th>
            <th>检测员</th>
            <th>提交时间</th>
            <th>页号 / 登记情况</th>
            <th>关联移送单</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="batch in batches" :key="batch.batch_no">
            <tr
              :data-testid="`batch-row-${batch.batch_no}`"
              :data-batch-no="batch.batch_no"
            >
              <td class="mono">{{ batch.batch_no }}</td>
              <td>{{ batch.book_id }}</td>
              <td>{{ batch.inspector || '—' }}</td>
              <td>{{ batch.created_at }}</td>
              <td>
                <span v-for="item in batch.items" :key="item.page" class="page-pill" :class="itemStateClass(item.state)">
                  第{{ item.page }}页
                  <template v-if="item.state === '已登记'">#{{ item.record_id }}</template>
                  <template v-else-if="item.state === '待纠正'">待纠正</template>
                  <template v-else-if="item.state === '已撤回'">已撤回</template>
                </span>
              </td>
              <td>
                <span v-if="batch.transfer_no" class="mono link-like">{{ batch.transfer_no }}</span>
                <span v-else class="muted">尚未形成</span>
              </td>
              <td class="row-actions">
                <button
                  class="link"
                  type="button"
                  :data-testid="`batch-expand-${batch.batch_no}`"
                  @click="toggleExpand(batch.batch_no)"
                >
                  {{ expanded[batch.batch_no] ? '收起记录' : '展开各页记录' }}
                </button>
                <button
                  v-if="batch.items.some((i) => i.state === '待纠正')"
                  class="link warn-link"
                  type="button"
                  :data-testid="`batch-continue-${batch.batch_no}`"
                  @click="openResume(batch)"
                >
                  补录未成功页
                </button>
              </td>
            </tr>
            <tr v-if="expanded[batch.batch_no]" class="expand-row">
              <td colspan="7">
                <div class="batch-detail" :data-testid="`batch-detail-${batch.batch_no}`">
                  <article
                    v-for="item in batch.items"
                    :key="`${batch.batch_no}-${item.page}`"
                    class="batch-item-card"
                    :data-testid="`batch-item-${batch.batch_no}-${item.page}`"
                    :data-state="item.state"
                  >
                    <header>
                      <strong>第 {{ item.page }} 页</strong>
                      <span class="badge" :class="itemBadgeClass(item.state)">{{ item.state }}</span>
                      <span v-if="item.level" class="level-tag" :class="levelClass(item.level)">{{ item.level }}</span>
                      <span class="record-ref">检测记录编号：{{ item.record_id ? `#${item.record_id}` : '尚未生成' }}</span>
                      <button
                        v-if="item.state === '待纠正'"
                        class="link warn-link"
                        type="button"
                        :data-testid="`batch-fix-${batch.batch_no}-${item.page}`"
                        @click="openResume(batch)"
                      >
                        补录该页
                      </button>
                    </header>
                    <p v-if="item.reason" class="item-reason" data-testid="batch-item-reason">
                      待纠正原因：{{ item.reason }}
                    </p>
                    <dl class="item-readings">
                      <div><dt>pH 值</dt><dd>{{ item.last_payload?.pH值 || '—' }}</dd></div>
                      <div><dt>纤维成分</dt><dd>{{ item.last_payload?.纤维成分 || '—' }}</dd></div>
                      <div><dt>墨迹状态</dt><dd>{{ item.last_payload?.墨迹状态 || '—' }}</dd></div>
                      <div><dt>虫蛀程度</dt><dd>{{ item.last_payload?.虫蛀程度 || '—' }}</dd></div>
                      <div class="span-2"><dt>失败处</dt><dd>{{ item.last_payload?.失败处 || '—' }}</dd></div>
                      <div class="span-2"><dt>有效读数</dt><dd>{{ item.last_payload?.有效读数 || '—' }}</dd></div>
                    </dl>
                  </article>
                </div>
              </td>
            </tr>
          </template>
          <tr v-if="!batches.length">
            <td colspan="7" class="empty-state">暂无批量抽检批次，点击「批量抽检登记」开始同册多页登记。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 抽检移送单列表 -->
    <h4 class="block-title">抽检移送单（修复人员领取与办理）</h4>
    <div class="table-scroll">
      <table class="data-table sampling-table">
        <thead>
          <tr>
            <th>移送单号</th>
            <th>移送内容</th>
            <th>古籍</th>
            <th>抽检页 / 异常页</th>
            <th>状态</th>
            <th>领取人</th>
            <th>冲突</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="tr in transfers"
            :key="tr.transfer_no"
            :data-testid="`transfer-row-${tr.transfer_no}`"
            :data-status="tr.status"
          >
            <td class="mono">{{ tr.transfer_no }}</td>
            <td class="transfer-title-cell">{{ tr.title }}</td>
            <td>{{ tr.book_id }}</td>
            <td>
              共 {{ tr.pages.length }} 页 /
              异常 {{ abnormalCount(tr) }} 页
              <span class="page-pill-list">
                <span v-for="p in tr.pages" :key="p.page" class="page-pill" :class="taskPillClass(p.task_state)">
                  {{ p.page }}
                </span>
              </span>
            </td>
            <td><span class="status-badge" :class="transferStatusClass(tr.status)">{{ tr.status }}</span></td>
            <td>{{ tr.claim?.by ?? '—' }}</td>
            <td>
              <span v-if="conflictPages(tr).length" class="conflict-count" data-testid="transfer-conflict-count">
                {{ conflictPages(tr).length }} 页撤回冲突
              </span>
              <span v-else class="muted">—</span>
            </td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`transfer-open-${tr.transfer_no}`"
                @click="openTransfer(tr.transfer_no)"
              >
                {{ tr.status === '待领取' ? '查看并领取' : '办理明细' }}
              </button>
            </td>
          </tr>
          <tr v-if="!transfers.length">
            <td colspan="8" class="empty-state">暂无抽检移送单。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 批量登记弹窗 -->
    <BatchRegisterModal
      v-if="showBatch"
      :resume-batch="resumeBatch"
      @close="closeBatch"
      @submitted="reload"
    />

    <!-- 移送办理抽屉 -->
    <TransferDrawer
      v-if="activeTransferNo"
      :transfer-no="activeTransferNo"
      @close="activeTransferNo = null"
      @changed="reload"
    />

    <!-- 新移送申请弹窗 -->
    <div v-if="showApply" class="modal-backdrop" data-testid="apply-modal" @click.self="showApply = false">
      <form class="modal apply-modal" @submit.prevent="submitApply">
        <h3>新建移送申请（仅有效异常页）</h3>
        <p class="apply-tip">已被复核撤回的检测页不会出现在可办理列表中，也不能随新申请移送。</p>
        <label class="apply-book">
          <span>古籍编号</span>
          <input v-model="applyBook" data-testid="apply-book" placeholder="如 BK-0001" />
        </label>
        <div class="apply-toolbar">
          <button class="btn" type="button" data-testid="apply-load-pages" @click="loadClaimable">
            读取可办理异常页
          </button>
          <span v-if="claimable.length" class="muted">共 {{ claimable.length }} 个有效异常页（已排除撤回页）</span>
        </div>
        <div class="claimable-list" data-testid="claimable-list">
          <label
            v-for="page in claimable"
            :key="page.record_id"
            class="claimable-item"
            :data-testid="`claimable-${page.record_id}`"
          >
            <input type="checkbox" :value="page.record_id" v-model="selectedIds" />
            <span class="claimable-main">
              <strong>第 {{ page.页号 }} 页 · 记录 #{{ page.record_id }}</strong>
              <span class="level-tag" :class="levelClass(page.酸化等级)">{{ page.酸化等级 }}</span>
              <span class="muted">pH {{ page.pH值 }} · {{ page.检测员 || '未注明检测员' }}</span>
              <span v-if="page.linked_transfer" class="linked-hint">已在移送单 {{ page.linked_transfer }} 中</span>
              <span class="claimable-fail">{{ page.失败处 || '—' }}</span>
            </span>
          </label>
          <p v-if="claimableLoaded && !claimable.length" class="empty-state">
            没有可办理的有效异常页（撤回页已排除）。
          </p>
        </div>
        <p v-if="applyError" class="sampling-error" data-testid="apply-error">{{ applyError }}</p>
        <div class="page-actions apply-actions">
          <button class="btn" type="button" data-testid="apply-cancel" @click="showApply = false">取消</button>
          <button class="btn primary" type="submit" data-testid="apply-submit" :disabled="applying || !selectedIds.length">
            {{ applying ? '提交中…' : `创建移送申请（${selectedIds.length} 页）` }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'

import BatchRegisterModal from './BatchRegisterModal.vue'
import TransferDrawer from './TransferDrawer.vue'
import { samplingRevision } from './sampling-bus'
import {
  samplingApi,
  type BatchDoc,
  type ClaimablePage,
  type TransferDoc,
} from './sampling-api'

const batches = ref<BatchDoc[]>([])
const transfers = ref<TransferDoc[]>([])
const loading = ref(false)
const error = ref('')
const expanded = reactive<Record<string, boolean>>({})

const showBatch = ref(false)
const resumeBatch = ref<BatchDoc | null>(null)
const activeTransferNo = ref<string | null>(null)

const showApply = ref(false)
const applyBook = ref('BK-0001')
const claimable = ref<ClaimablePage[]>([])
const claimableLoaded = ref(false)
const selectedIds = ref<number[]>([])
const applying = ref(false)
const applyError = ref('')

const correctCount = computed(() =>
  batches.value.reduce((sum, b) => sum + b.items.filter((i) => i.state === '待纠正').length, 0),
)
const conflictCount = computed(() =>
  transfers.value.reduce((sum, t) => sum + conflictPages(t).length, 0),
)
const pendingClaimCount = computed(() => transfers.value.filter((t) => t.status === '待领取').length)
const doneTransferCount = computed(() => transfers.value.filter((t) => t.status === '已完成').length)

function conflictPages(tr: TransferDoc) {
  return tr.pages.filter((p) => p.task_state === '待复核接续')
}
function abnormalCount(tr: TransferDoc) {
  return tr.pages.filter((p) => p.abnormal).length
}

function itemStateClass(state: string): string {
  if (state === '已登记') return 'pill-ok'
  if (state === '待纠正') return 'pill-warn'
  return 'pill-bad'
}
function itemBadgeClass(state: string): string {
  if (state === '已登记') return 'badge-ok'
  if (state === '待纠正') return 'badge-warn'
  return 'badge-bad'
}
function taskPillClass(state: string): string {
  if (state === '已完成') return 'pill-ok'
  if (state === '进行中') return 'pill-running'
  if (state === '待复核接续') return 'pill-bad'
  if (state === '无需修复') return 'pill-muted'
  return 'pill-warn'
}
function transferStatusClass(status: string): string {
  if (status === '已完成') return 'st-done'
  if (status === '处理中') return 'st-running'
  if (status === '已领取') return 'st-claimed'
  return 'st-pending'
}
function levelClass(level?: string): string {
  if (level === '严重酸化') return 'level-bad'
  if (level === '酸化') return 'level-warn'
  if (level === '正常') return 'level-ok'
  return 'level-muted'
}

function toggleExpand(no: string) {
  expanded[no] = !expanded[no]
}

function openNewBatch() {
  resumeBatch.value = null
  showBatch.value = true
}

function openResume(batch: BatchDoc) {
  resumeBatch.value = batch
  showBatch.value = true
}

function closeBatch() {
  showBatch.value = false
  resumeBatch.value = null
}

function openTransfer(no: string) {
  activeTransferNo.value = no
}

async function reload() {
  loading.value = true
  error.value = ''
  try {
    const [batchResult, transferResult] = await Promise.all([
      samplingApi.listBatches(),
      samplingApi.listTransfers(),
    ])
    batches.value = batchResult.items
    transfers.value = transferResult.items
  } catch (e) {
    error.value = e instanceof Error ? e.message : '批量抽检数据读取失败'
  } finally {
    loading.value = false
  }
}

function openApply() {
  applyError.value = ''
  claimable.value = []
  claimableLoaded.value = false
  selectedIds.value = []
  showApply.value = true
  void loadClaimable()
}

async function loadClaimable() {
  applyError.value = ''
  try {
    const result = await samplingApi.claimablePages(applyBook.value.trim() || undefined)
    claimable.value = result.items
    claimableLoaded.value = true
  } catch (e) {
    applyError.value = e instanceof Error ? e.message : '可办理页读取失败'
  }
}

async function submitApply() {
  applying.value = true
  applyError.value = ''
  try {
    const res = await samplingApi.applyTransfer({
      book_id: applyBook.value.trim(),
      operator: '检测员',
      record_ids: selectedIds.value,
    })
    if (!res.ok) {
      applyError.value = res.message
      return
    }
    showApply.value = false
    await reload()
    if (res.transfer) activeTransferNo.value = res.transfer.transfer_no
  } catch (e) {
    applyError.value = e instanceof Error ? e.message : '移送申请创建失败'
  } finally {
    applying.value = false
  }
}

watch(samplingRevision, () => {
  void reload()
})

onMounted(reload)
</script>

<style scoped>
.sampling-panel {
  margin: 18px 0 8px;
  padding: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
}
.sampling-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.sampling-title { margin: 0 0 4px; font-size: 18px; color: #163e32; }
.sampling-desc { margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.7; max-width: 760px; }
.sampling-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.sampling-chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 6px; }
.chip {
  font-size: 12.5px;
  background: #f1f5f2;
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 5px 12px;
  color: #344e40;
}
.chip strong { font-family: 'IBM Plex Mono', monospace; margin-left: 4px; }
.chip-warn { background: #fdf0dd; border-color: #ecd0a3; color: #9a5b06; }
.chip-bad { background: #fde7e5; border-color: #f2b8b5; color: #b42318; }
.chip-ok { background: #e7f4e8; border-color: #bfe3c4; color: #1d6b32; }
.sampling-error {
  background: #fef3f2; border: 1px solid #f2b8b5; color: #b42318;
  border-radius: 8px; padding: 9px 12px; font-size: 13px;
}
.sampling-loading { color: var(--muted); font-size: 13px; }
.block-title { margin: 18px 0 8px; font-size: 15px; color: #163e32; }
.sampling-table { font-size: 12.5px; }
.mono { font-family: 'IBM Plex Mono', monospace; font-size: 12px; white-space: nowrap; }
.link-like { color: #1d4e89; }
.muted { color: var(--muted); }
.warn-link { color: #9a5b06; }
.page-pill-list { display: inline-flex; flex-wrap: wrap; gap: 4px; margin-left: 6px; }
.page-pill {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  margin: 1px 2px 1px 0;
  background: #eef2ef;
  color: #50665e;
  white-space: nowrap;
}
.pill-ok { background: #e7f4e8; color: #1d6b32; }
.pill-warn { background: #fdf0dd; color: #9a5b06; }
.pill-bad { background: #fde7e5; color: #b42318; font-weight: 600; }
.pill-running { background: #e3edff; color: #1d4e89; }
.pill-muted { background: #f1f5f2; color: #50665e; }
.status-badge, .badge, .level-tag {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
}
.badge-ok { background: #e7f4e8; color: #1d6b32; }
.badge-warn { background: #fde7e5; color: #b42318; }
.level-bad { background: #fde7e5; color: #b42318; font-weight: 700; }
.level-warn { background: #fdf0dd; color: #9a5b06; }
.level-ok { background: #e7f4e8; color: #1d6b32; }
.level-muted { background: #eef2ef; color: var(--muted); }
.st-pending { background: #eef2ef; color: #50665e; }
.st-claimed { background: #e3edff; color: #1d4e89; }
.st-running { background: #fdf0dd; color: #9a5b06; }
.st-done { background: #e7f4e8; color: #1d6b32; }
.conflict-count { color: #b42318; font-weight: 600; font-size: 12px; white-space: nowrap; }
.transfer-title-cell { max-width: 260px; }
.expand-row > td { background: #f7faf8; }
.batch-detail { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 10px; padding: 6px 2px; }
.batch-item-card {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  background: #fff;
}
.batch-item-card[data-state='待纠正'] { border-color: #ecd0a3; background: #fffdf8; }
.batch-item-card[data-state='已撤回'] { border-color: #f2b8b5; background: #fff8f7; }
.batch-item-card header { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.record-ref { font-size: 11.5px; color: var(--muted); font-family: 'IBM Plex Mono', monospace; }
.item-reason { margin: 4px 0; color: #b42318; font-size: 12.5px; line-height: 1.6; }
.item-readings { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 12px; margin: 0; }
.item-readings dt { font-size: 11px; color: var(--muted); }
.item-readings dd { margin: 0 0 4px; font-size: 12.5px; line-height: 1.5; word-break: break-word; }
.item-readings .span-2 { grid-column: span 2; }
.apply-modal { width: min(640px, 100%); }
.apply-tip { font-size: 12.5px; color: #9a5b06; background: #fdf0dd; border-radius: 8px; padding: 8px 10px; }
.apply-book { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); margin-bottom: 10px; }
.apply-book input { font: inherit; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; }
.apply-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
.claimable-list { display: flex; flex-direction: column; gap: 8px; max-height: 38vh; overflow-y: auto; }
.claimable-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  cursor: pointer;
  background: #fff;
}
.claimable-item input { margin-top: 3px; }
.claimable-main { display: flex; flex-direction: column; gap: 3px; font-size: 12.5px; }
.claimable-main .level-tag { align-self: flex-start; }
.linked-hint { color: #1d4e89; font-size: 11.5px; }
.claimable-fail { color: #50665e; line-height: 1.5; }
.apply-actions { justify-content: flex-end; margin-top: 14px; }
@media (max-width: 720px) {
  .sampling-panel { padding: 12px; }
  .reading-grid { grid-template-columns: 1fr; }
}
</style>
