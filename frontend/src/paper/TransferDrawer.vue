<template>
  <div class="modal-backdrop drawer-backdrop" data-testid="transfer-drawer" @click.self="close">
    <section class="modal transfer-drawer" :data-transfer-no="transferNo">
      <header class="drawer-head">
        <div>
          <h3>抽检移送单办理</h3>
          <p class="drawer-title">{{ tr?.title || transferNo }}</p>
          <p class="drawer-meta">
            <span data-testid="drawer-no">单号 {{ transferNo }}</span>
            <span>批次 {{ tr?.batch_no }}</span>
            <span>古籍 {{ tr?.book_id }}</span>
            <span class="status-badge" :class="statusClass(tr?.status)">{{ tr?.status || '加载中' }}</span>
          </p>
        </div>
        <button class="btn ghost close-x" type="button" data-testid="transfer-drawer-close" @click="close">×</button>
      </header>

      <p v-if="error" class="drawer-error" role="alert" data-testid="drawer-error">{{ error }}</p>
      <p v-if="loading" class="drawer-loading" role="status">正在读取移送单…</p>

      <template v-if="tr">
        <!-- 领取区 -->
        <div v-if="tr.status === '待领取'" class="claim-box" data-testid="claim-box">
          <div class="claim-fields">
            <label>
              <span>修复师（领取人）</span>
              <input v-model="restorer" data-testid="claim-operator" placeholder="修复师姓名" />
            </label>
            <label class="claim-note">
              <span>领取备注</span>
              <input v-model="claimNote" data-testid="claim-note" placeholder="领取哪些异常页、现场情况" />
            </label>
          </div>
          <button
            class="btn primary"
            type="button"
            :data-testid="`claim-${transferNo}`"
            :disabled="busy || !restorer.trim()"
            @click="doClaim"
          >
            {{ busy ? '办理中…' : '修复师领取本移送单' }}
          </button>
        </div>

        <div v-else-if="tr.claim" class="claim-info" data-testid="claim-info">
          <strong>已领取：{{ tr.claim.by }}</strong>
          <span>领取时间 {{ tr.claim.at }}</span>
          <span v-if="tr.claim.note" class="claim-note-text">备注：{{ tr.claim.note }}</span>
        </div>

        <div v-if="tr.confirmed_snapshot" class="freeze-box" data-testid="confirmed-snapshot">
          <strong>✓ 移送确认已完成，检测页与读数已冻结留档</strong>
          <span>确认人 {{ tr.confirmed_snapshot.confirmed_by }} · {{ tr.confirmed_snapshot.confirmed_at }}</span>
          <span v-if="tr.confirmed_snapshot.note">说明：{{ tr.confirmed_snapshot.note }}</span>
        </div>

        <!-- 逐页办理 -->
        <div class="page-task-list">
          <article
            v-for="p in tr.pages"
            :key="p.page"
            class="task-card"
            :class="{ conflict: p.task_state === '待复核接续', done: p.task_state === '已完成' }"
            :data-testid="`transfer-page-${p.page}`"
            :data-task-state="p.task_state"
          >
            <header class="task-head">
              <h4>第 {{ p.page }} 页</h4>
              <span class="level-tag" :class="levelClass(p.level)">{{ p.level }}</span>
              <span class="task-badge" :class="taskClass(p.task_state)" data-testid="page-state">
                {{ p.task_state }}
              </span>
              <span class="record-ref">检测记录 #{{ p.record_id ?? '—' }}</span>
            </header>

            <dl class="reading-grid">
              <div><dt>采用 pH</dt><dd>{{ p.adopted?.pH值 ?? '—' }}</dd></div>
              <div><dt>纤维成分</dt><dd>{{ p.adopted?.纤维成分 || '—' }}</dd></div>
              <div><dt>墨迹状态</dt><dd>{{ p.adopted?.墨迹状态 || '—' }}</dd></div>
              <div><dt>虫蛀程度</dt><dd>{{ p.adopted?.虫蛀程度 || '—' }}</dd></div>
              <div class="span-2"><dt>失败处</dt><dd>{{ p.adopted?.失败处 || '无' }}</dd></div>
              <div class="span-2"><dt>有效读数</dt><dd>{{ p.adopted?.有效读数 || '—' }}</dd></div>
              <div><dt>检测员</dt><dd>{{ p.adopted?.检测员 || '—' }}</dd></div>
              <div><dt>读数时间</dt><dd>{{ p.adopted?.采样时间 || '—' }}</dd></div>
            </dl>

            <div
              v-if="p.conflict"
              class="conflict-banner"
              :data-testid="`conflict-${p.page}`"
              role="alert"
            >
              <p class="conflict-title">⚠ 领取与撤回冲突：该页结果已被复核员撤回，当前待复核接续</p>
              <p>撤回人：{{ p.conflict.operator }}（{{ p.conflict.at }}）</p>
              <p>撤回原因：{{ p.conflict.reason }}</p>
              <p class="qualification">
                资格说明：本页仍凭移送单 {{ transferNo }} 的原领取记录（{{ tr.claim?.by }}，
                {{ tr.claim?.at }}）具备实际开工资格；在重新核对或显式接续前，不会被当作已完成处理。
              </p>
              <p v-if="p.conflict.acknowledged" class="ack-line">
                已显式知悉冲突：{{ p.conflict.acknowledged_by }} 于 {{ p.conflict.acknowledged_at }} 接续开工
              </p>
            </div>

            <div v-if="p.source_withdrawn_after_complete" class="post-withdraw-note">
              源记录事后撤回：{{ p.withdraw_note }}；移送确认快照已保留当时读数。
            </div>

            <div v-if="p.work" class="work-info">
              <span v-if="p.work.started_at">开工：{{ p.work.started_by }} · {{ p.work.started_at }}<template v-if="p.work.start_note">（{{ p.work.start_note }}）</template></span>
              <span v-if="p.work.completed_at">完工：{{ p.work.completed_by }} · {{ p.work.completed_at }}<template v-if="p.work.complete_note">（{{ p.work.complete_note }}）</template></span>
            </div>

            <!-- 正常页 -->
            <p v-if="!p.abnormal" class="task-line muted">判定正常，不属于异常修复页，无需办理工序。</p>

            <!-- 待领取 -->
            <p v-else-if="tr.status === '待领取'" class="task-line muted">移送单尚未领取，领取后可对该异常页逐页开工。</p>

            <!-- 待开工 -->
            <div v-else-if="p.task_state === '待开工' && tr.status !== '已完成'" class="task-actions">
              <button
                class="btn primary"
                type="button"
                :data-testid="`page-start-${p.page}`"
                :disabled="busy"
                @click="doStart(p.page, false)"
              >
                逐页开工
              </button>
            </div>

            <!-- 进行中：完工 -->
            <div v-else-if="p.task_state === '进行中' && tr.status !== '已完成'" class="task-actions complete-row">
              <input
                v-model="completeNotes[p.page]"
                :data-testid="`page-complete-note-${p.page}`"
                placeholder="完工说明（修复工艺/材料）"
              />
              <button
                class="btn primary"
                type="button"
                :data-testid="`page-complete-${p.page}`"
                :disabled="busy"
                @click="doComplete(p.page)"
              >
                完工确认
              </button>
            </div>

            <!-- 已完成 -->
            <p v-else-if="p.task_state === '已完成'" class="task-line done-line">
              ✓ 该页已完成修复办理{{ tr.confirmed_snapshot ? '，读数已随移送确认冻结' : '' }}。
            </p>

            <!-- 冲突待复核：重新核对 / 凭原单接续 -->
            <div v-else-if="p.task_state === '待复核接续' && tr.status !== '已完成'" class="conflict-actions">
              <div class="recheck-block">
                <button
                  class="btn"
                  type="button"
                  :data-testid="`page-recheck-open-${p.page}`"
                  @click="toggleRecheck(p.page)"
                >
                  {{ recheckOpen[p.page] ? '收起重新核对' : '单独办理重新核对' }}
                </button>
                <div v-if="recheckOpen[p.page]" class="recheck-form" :data-testid="`recheck-form-${p.page}`">
                  <label>
                    <span>复核 pH（0-14）</span>
                    <input v-model="recheckForm[p.page].pH值" :data-testid="`recheck-ph-${p.page}`" inputmode="decimal" />
                  </label>
                  <label class="span-2">
                    <span>复核失败处说明</span>
                    <input v-model="recheckForm[p.page].失败处" :data-testid="`recheck-failure-${p.page}`" />
                  </label>
                  <label class="span-2">
                    <span>复核有效读数</span>
                    <input v-model="recheckForm[p.page].有效读数" :data-testid="`recheck-reading-${p.page}`" />
                  </label>
                  <button
                    class="btn primary"
                    type="button"
                    :data-testid="`page-recheck-${p.page}`"
                    :disabled="busy"
                    @click="doRecheck(p.page)"
                  >
                    提交重新核对（生成新检测记录）
                  </button>
                </div>
              </div>
              <label class="ack-line-check">
                <input
                  type="checkbox"
                  v-model="ack[p.page]"
                  :data-testid="`ack-conflict-${p.page}`"
                />
                <span>已知悉该页撤回冲突，凭原已领取的单接续开工（冲突留痕）</span>
              </label>
              <button
                class="btn"
                type="button"
                :data-testid="`page-start-original-${p.page}`"
                :disabled="busy || !ack[p.page]"
                @click="doStart(p.page, true)"
              >
                凭原单接续开工
              </button>
            </div>
          </article>
        </div>

        <footer class="drawer-footer">
          <p class="footer-hint">
            全部异常页完工后可做移送确认；确认时冻结各页当时实际采用的检测页与读数。
          </p>
          <button
            v-if="tr.status !== '已完成'"
            class="btn primary"
            type="button"
            :data-testid="`transfer-confirm-${transferNo}`"
            :disabled="busy"
            @click="doConfirm"
          >
            {{ confirmArmed ? '再次点击确认：冻结快照并完成移送' : '移送确认（冻结检测页与读数）' }}
          </button>
          <span v-else class="badge badge-ok" data-testid="transfer-finished-badge">移送单已完成</span>
        </footer>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  samplingApi,
  type TransferDoc,
} from '@/paper/sampling-api'
import { bumpSampling } from '@/paper/sampling-bus'

const props = defineProps<{ transferNo: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'changed'): void }>()

const tr = ref<TransferDoc | null>(null)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const restorer = ref('张师傅')
const claimNote = ref('')
const confirmArmed = ref(false)
const completeNotes = reactive<Record<string, string>>({})
const recheckOpen = reactive<Record<string, boolean>>({})
const ack = reactive<Record<string, boolean>>({})
const recheckForm = reactive<Record<string, { pH值: string; 失败处: string; 有效读数: string }>>({})

function ensureRecheckForm(page: string) {
  if (!recheckForm[page]) recheckForm[page] = { pH值: '', 失败处: '', 有效读数: '' }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    tr.value = await samplingApi.getTransfer(props.transferNo)
    if (tr.value.claim?.by) restorer.value = tr.value.claim.by
    for (const p of tr.value.pages) ensureRecheckForm(p.page)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '移送单读取失败'
  } finally {
    loading.value = false
  }
}

function close() {
  emit('close')
}

function statusClass(status?: string): string {
  if (status === '已完成') return 'st-done'
  if (status === '处理中') return 'st-running'
  if (status === '已领取') return 'st-claimed'
  return 'st-pending'
}

function taskClass(state: string): string {
  if (state === '已完成') return 'task-done'
  if (state === '进行中') return 'task-running'
  if (state === '待复核接续') return 'task-conflict'
  if (state === '无需修复') return 'task-normal'
  return 'task-pending'
}

function levelClass(level: string): string {
  if (level === '严重酸化') return 'level-bad'
  if (level === '酸化') return 'level-warn'
  if (level === '正常') return 'level-ok'
  return 'level-muted'
}

function toggleRecheck(page: string) {
  ensureRecheckForm(page)
  recheckOpen[page] = !recheckOpen[page]
}

async function runAction(fn: () => Promise<{ ok: boolean; message: string; transfer?: TransferDoc }>) {
  busy.value = true
  error.value = ''
  try {
    const res = await fn()
    if (!res.ok) {
      error.value = res.message
      return false
    }
    if (res.transfer) tr.value = res.transfer
    bumpSampling()
    emit('changed')
    return true
  } catch (e) {
    error.value = e instanceof Error ? e.message : '办理失败'
    return false
  } finally {
    busy.value = false
  }
}

async function doClaim() {
  await runAction(() =>
    samplingApi.claim(props.transferNo, { 修复师: restorer.value.trim(), note: claimNote.value.trim() }),
  )
}

async function doStart(page: string, acknowledge: boolean) {
  const ok = await runAction(() =>
    samplingApi.startPage(props.transferNo, page, {
      operator: restorer.value.trim() || tr.value?.claim?.by || '修复师',
      note: acknowledge ? '已知悉撤回冲突，凭原领取单接续开工' : '',
      acknowledge_conflict: acknowledge,
    }),
  )
  if (ok) ack[page] = false
}

async function doComplete(page: string) {
  await runAction(() =>
    samplingApi.completePage(props.transferNo, page, {
      operator: restorer.value.trim() || tr.value?.claim?.by || '修复师',
      note: completeNotes[page]?.trim() ?? '',
    }),
  )
}

async function doRecheck(page: string) {
  ensureRecheckForm(page)
  const form = recheckForm[page]
  if (!form.pH值.trim()) {
    error.value = '请填写重新核对的 pH 值（0-14）'
    return
  }
  const ok = await runAction(() =>
    samplingApi.recheckPage(props.transferNo, page, {
      operator: '孙复核',
      pH值: form.pH值.trim(),
      失败处: form.失败处.trim(),
      有效读数: form.有效读数.trim(),
    }),
  )
  if (ok) {
    recheckOpen[page] = false
    recheckForm[page] = { pH值: '', 失败处: '', 有效读数: '' }
  }
}

async function doConfirm() {
  if (!confirmArmed.value) {
    confirmArmed.value = true
    return
  }
  const ok = await runAction(() =>
    samplingApi.confirmTransfer(props.transferNo, {
      operator: restorer.value.trim() || tr.value?.claim?.by || '修复师',
    }),
  )
  if (ok) confirmArmed.value = false
}

onMounted(load)
</script>

<style scoped>
.drawer-backdrop {
  z-index: 30;
  padding: 24px;
}
.transfer-drawer {
  width: min(1080px, 100%);
  max-height: 92vh;
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
}
.drawer-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 12px;
}
.drawer-head h3 { margin: 0 0 4px; font-size: 19px; }
.drawer-title { margin: 0 0 6px; font-size: 13.5px; color: #344e40; font-weight: 600; }
.drawer-meta { display: flex; flex-wrap: wrap; gap: 12px; margin: 0; font-size: 12.5px; color: var(--muted); }
.close-x { min-height: auto; padding: 2px 10px; font-size: 20px; }
.drawer-error {
  background: #fef3f2; border: 1px solid #f2b8b5; color: #b42318;
  border-radius: 8px; padding: 9px 12px; font-size: 13px; margin: 12px 0 0;
}
.drawer-loading { color: var(--muted); font-size: 13px; }
.claim-box {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
  background: #f4f7f4;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin: 14px 0;
}
.claim-fields { display: flex; gap: 12px; flex: 1; flex-wrap: wrap; }
.claim-fields label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.claim-fields input { font: inherit; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; min-width: 160px; }
.claim-note { flex: 1; min-width: 220px; }
.claim-info, .freeze-box {
  display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center;
  border-radius: 10px; padding: 10px 14px; margin: 14px 0; font-size: 13px;
}
.claim-info { background: #eef4ff; border: 1px solid #c7d9f7; color: #1d4e89; }
.claim-note-text { width: 100%; }
.freeze-box { background: #e7f4e8; border: 1px solid #bfe3c4; color: #1d6b32; flex-direction: column; align-items: flex-start; }
.page-task-list { display: flex; flex-direction: column; gap: 12px; overflow-y: auto; padding: 14px 2px; }
.task-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  background: #fff;
}
.task-card.conflict { border-color: #e5a39c; background: #fff8f7; }
.task-card.done { border-color: #bfe3c4; background: #fbfefb; }
.task-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.task-head h4 { margin: 0; font-size: 15px; }
.record-ref { margin-left: auto; font-size: 12px; color: var(--muted); font-family: 'IBM Plex Mono', monospace; }
.level-tag, .task-badge, .status-badge {
  display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; white-space: nowrap;
}
.level-bad { background: #fde7e5; color: #b42318; font-weight: 700; }
.level-warn { background: #fdf0dd; color: #9a5b06; }
.level-ok { background: #e7f4e8; color: #1d6b32; }
.level-muted { background: #eef2ef; color: var(--muted); }
.task-pending { background: #eef2ef; color: #50665e; }
.task-running { background: #e3edff; color: #1d4e89; }
.task-done { background: #e7f4e8; color: #1d6b32; }
.task-conflict { background: #fde7e5; color: #b42318; font-weight: 700; }
.task-normal { background: #f1f5f2; color: #50665e; }
.status-badge.st-pending { background: #eef2ef; color: #50665e; }
.status-badge.st-claimed { background: #e3edff; color: #1d4e89; }
.status-badge.st-running { background: #fdf0dd; color: #9a5b06; }
.status-badge.st-done { background: #e7f4e8; color: #1d6b32; }
.reading-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 0 0 10px;
}
.reading-grid > div { min-width: 0; }
.reading-grid .span-2 { grid-column: span 2; }
.reading-grid dt { font-size: 11.5px; color: var(--muted); margin-bottom: 2px; }
.reading-grid dd { margin: 0; font-size: 13px; line-height: 1.55; word-break: break-word; }
.conflict-banner {
  background: #fde7e5;
  border: 1px solid #f2b8b5;
  border-radius: 8px;
  padding: 10px 12px;
  margin: 8px 0;
  font-size: 12.5px;
  color: #7a271a;
}
.conflict-banner p { margin: 3px 0; line-height: 1.6; }
.conflict-title { font-weight: 700; color: #b42318; }
.qualification { background: #fff; border-radius: 6px; padding: 6px 8px; }
.ack-line { color: #1d6b32; font-weight: 600; }
.post-withdraw-note { font-size: 12px; color: #9a5b06; background: #fdf0dd; border-radius: 6px; padding: 6px 10px; margin: 8px 0; }
.work-info { display: flex; flex-direction: column; gap: 2px; font-size: 12.5px; color: #344e40; background: #f4f7f4; border-radius: 6px; padding: 8px 10px; margin: 8px 0; }
.task-line { margin: 6px 0 0; font-size: 13px; }
.task-line.muted { color: var(--muted); }
.done-line { color: #1d6b32; font-weight: 600; }
.task-actions { display: flex; gap: 10px; align-items: center; margin-top: 8px; flex-wrap: wrap; }
.complete-row input { flex: 1; min-width: 220px; font: inherit; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; }
.conflict-actions { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; align-items: flex-start; }
.recheck-block { width: 100%; }
.recheck-form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 12px;
  margin-top: 8px;
  padding: 10px 12px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.recheck-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.recheck-form .span-2 { grid-column: span 2; }
.recheck-form input { font: inherit; padding: 7px 9px; border: 1px solid #9eafa4; border-radius: 6px; }
.ack-line-check { display: flex; gap: 8px; align-items: flex-start; font-size: 12.5px; color: #7a271a; cursor: pointer; }
.ack-line-check input { margin-top: 2px; }
.drawer-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  border-top: 1px solid var(--border);
  padding-top: 12px;
  margin-top: 8px;
  flex-wrap: wrap;
}
.footer-hint { margin: 0; font-size: 12px; color: var(--muted); flex: 1; min-width: 240px; }
.badge-ok { background: #e7f4e8; color: #1d6b32; padding: 6px 14px; border-radius: 999px; font-size: 13px; font-weight: 600; }
@media (max-width: 720px) {
  .drawer-backdrop { padding: 8px; }
  .reading-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .reading-grid .span-2 { grid-column: span 2; }
  .recheck-form { grid-template-columns: 1fr; }
  .recheck-form .span-2 { grid-column: span 1; }
}
</style>
