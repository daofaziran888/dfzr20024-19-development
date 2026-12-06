/** 批量抽检 / 抽检移送单的前端接口封装与类型。 */
import { request } from '@/api/client'

export type PageState = '已登记' | '待纠正' | '已撤回'

export interface BatchPageResult {
  page: string
  ok: boolean
  skipped?: boolean
  record_id?: number
  state: PageState | string
  level?: string
  abnormal?: boolean
  reason?: string | null
  message: string
}

export interface ReadingSnapshot {
  页号?: string
  检测记录编号?: number | null
  pH值?: string
  酸化等级?: string
  纤维成分?: string
  墨迹状态?: string
  虫蛀程度?: string
  失败处?: string
  有效读数?: string
  检测员?: string
  采样时间?: string
  [key: string]: unknown
}

export interface BatchItem {
  page: string
  state: PageState | string
  record_id: number | null
  reason: string | null
  level: string
  abnormal: boolean
  attempts: number
  last_payload: Record<string, string>
  created_at: string
  updated_at: string
}

export interface BatchDoc {
  batch_no: string
  book_id: string
  inspector: string
  remark: string
  created_at: string
  updated_at: string
  items: BatchItem[]
  transfer_no: string | null
  status: string
  source?: string
}

export interface ConflictInfo {
  type: string
  record_id?: number
  operator: string
  reason: string
  at: string
  acknowledged?: boolean
  acknowledged_at?: string
  acknowledged_by?: string
}

export interface WorkInfo {
  started_at?: string
  started_by?: string
  start_note?: string
  completed_at?: string
  completed_by?: string
  complete_note?: string
}

export interface TransferPage {
  page: string
  record_id: number | null
  abnormal: boolean
  level: string
  snapshot: ReadingSnapshot
  adopted: ReadingSnapshot
  task_state: string
  assignee: string | null
  conflict: ConflictInfo | null
  work: WorkInfo | null
  recheck: {
    record_id: number
    at: string
    by: string
    level: string
    snapshot: ReadingSnapshot
  } | null
  history: Array<Record<string, unknown>>
  source_withdrawn_after_complete?: boolean
  withdraw_note?: string
}

export interface ClaimInfo {
  by: string
  at: string
  note: string
}

export interface ConfirmedSnapshot {
  confirmed_at: string
  confirmed_by: string
  note: string
  transfer_no: string
  batch_no: string
  book_id: string
  pages: Array<{
    page: string
    record_id: number | null
    abnormal: boolean
    task_state: string
    adopted_reading: ReadingSnapshot
    work: WorkInfo | null
  }>
}

export interface TransferDoc {
  transfer_no: string
  batch_no: string
  book_id: string
  title: string
  created_by: string
  created_at: string
  updated_at: string
  status: string
  claim: ClaimInfo | null
  pages: TransferPage[]
  confirmed_snapshot: ConfirmedSnapshot | null
  source?: string
}

export interface BatchSubmitPayload {
  batch_no?: string
  book_id: string
  inspector?: string
  remark?: string
  items: BatchPageDraft[]
}

export interface BatchPageDraft {
  page: string
  pH值: string
  纤维成分: string
  墨迹状态: string
  虫蛀程度: string
  失败处: string
  有效读数: string
}

export interface BatchSubmitResponse {
  ok: boolean
  message: string
  batch_no: string
  transfer_no: string | null
  partial: boolean
  success_count: number
  failed_count: number
  results: BatchPageResult[]
  batch: BatchDoc
  transfer: TransferDoc | null
}

export interface ActionResponse<T = TransferDoc> {
  ok: boolean
  message: string
  transfer?: T
  batch?: BatchDoc
  recheck_record_id?: number
  affected_transfers?: string[]
  record?: Record<string, unknown>
  rejected?: Array<{ page: string; record_id: number; reason: string }>
}

export interface ClaimablePage {
  record_id: number
  古籍编号: string
  页号: string
  pH值: string
  酸化等级: string
  失败处: string
  有效读数: string
  检测员: string
  status: string
  linked_transfer: string | null
}

export interface BookOption {
  id: number
  馆藏编号: string
  书名: string
  版本年代: string
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  })
  return (await response.json()) as T
}

export const samplingApi = {
  listBatches: () => getJson<{ items: BatchDoc[]; total: number }>('/api/paper_test/batches'),
  getBatch: (no: string) => getJson<BatchDoc>(`/api/paper_test/batches/${encodeURIComponent(no)}`),
  listTransfers: () => getJson<{ items: TransferDoc[]; total: number }>('/api/paper_test/transfers'),
  getTransfer: (no: string) =>
    getJson<TransferDoc>(`/api/paper_test/transfers/${encodeURIComponent(no)}`),
  bookPages: (bookId: string) =>
    getJson<{ book_id: string; page_count: number; known_pages: Array<Record<string, unknown>> }>(
      `/api/paper_test/book-pages?book_id=${encodeURIComponent(bookId)}`,
    ),
  claimablePages: (bookId?: string) =>
    getJson<{ items: ClaimablePage[]; total: number }>(
      `/api/paper_test/claimable-pages${bookId ? `?book_id=${encodeURIComponent(bookId)}` : ''}`,
    ),
  confirmedBooks: () =>
    getJson<{ items: BookOption[]; confirmed: number }>('/api/cross/books/confirmed'),
  submitBatch: (payload: BatchSubmitPayload) =>
    postJson<BatchSubmitResponse>('/api/paper_test/batch-submit', payload),
  claim: (no: string, body: { 修复师: string; note?: string }) =>
    postJson<ActionResponse>(`/api/paper_test/transfers/${encodeURIComponent(no)}/claim`, body),
  startPage: (no: string, page: string, body: Record<string, unknown>) =>
    postJson<ActionResponse>(
      `/api/paper_test/transfers/${encodeURIComponent(no)}/pages/${encodeURIComponent(page)}/start`,
      body,
    ),
  completePage: (no: string, page: string, body: Record<string, unknown>) =>
    postJson<ActionResponse>(
      `/api/paper_test/transfers/${encodeURIComponent(no)}/pages/${encodeURIComponent(page)}/complete`,
      body,
    ),
  recheckPage: (no: string, page: string, body: Record<string, unknown>) =>
    postJson<ActionResponse>(
      `/api/paper_test/transfers/${encodeURIComponent(no)}/pages/${encodeURIComponent(page)}/recheck`,
      body,
    ),
  confirmTransfer: (no: string, body: Record<string, unknown>) =>
    postJson<ActionResponse>(
      `/api/paper_test/transfers/${encodeURIComponent(no)}/confirm`,
      body,
    ),
  withdrawRecord: (recordId: number, body: { operator: string; reason: string }) =>
    postJson<ActionResponse & { affected_transfers: string[] }>(
      `/api/paper_test/records/${recordId}/withdraw`,
      body,
    ),
  applyTransfer: (body: { book_id: string; operator?: string; record_ids: number[]; pages?: string[] }) =>
    postJson<ActionResponse>(`/api/paper_test/transfers/apply`, body),
}

/** 与后端一致的 pH 分级，用于登记窗即时提示。 */
export function phHint(phRaw: string): { text: string; tone: 'ok' | 'warn' | 'bad' | 'muted' } {
  const text = phRaw.trim()
  if (!text) return { text: '填写 pH 后自动判定', tone: 'muted' }
  const ph = Number(text)
  if (!Number.isFinite(ph)) return { text: 'pH 必须是数字', tone: 'bad' }
  if (ph < 0 || ph > 14) return { text: `pH ${text} 超出 0-14 范围`, tone: 'bad' }
  if (ph < 4) return { text: `严重酸化（pH ${text}）· 异常移送`, tone: 'bad' }
  if (ph < 5.5) return { text: `酸化（pH ${text}）· 异常移送`, tone: 'warn' }
  return { text: `正常（pH ${text}）`, tone: 'ok' }
}

export function makeBatchNo(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  const stamp = `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`
  return `PC-${stamp}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`
}

export function emptyDraft(page = ''): BatchPageDraft {
  return {
    page,
    pH值: '',
    纤维成分: '',
    墨迹状态: '',
    虫蛀程度: '',
    失败处: '',
    有效读数: '',
  }
}

/** 任务叙事中的 BK-0001 第 1、3、5 页演示读数。 */
export function demoDrafts(): BatchPageDraft[] {
  return [
    {
      page: '1', pH值: '3.2', 纤维成分: '竹纸，纤维交织松散，麻纤维约3%',
      墨迹状态: '墨色发灰，页角墨迹轻微洇散', 虫蛀程度: '轻度虫蛀，虫孔约8处',
      失败处: '第1页整页严重酸化：pH 3.2，纸面发黄发脆，页角掉渣、书口碎裂',
      有效读数: 'pH 3.2（便携pH计；页心3.3/页角3.1两次测点均值）',
    },
    {
      page: '3', pH值: '3.5', 纤维成分: '竹纸，楮皮掺入约10%',
      墨迹状态: '墨色稳定，局部有褐变', 虫蛀程度: '中度虫蛀，面积约12%',
      失败处: '第3页严重酸化：pH 3.5，页边脆化，虫蛀孔连片',
      有效读数: 'pH 3.5（登记时便携pH计读数）',
    },
    {
      page: '5', pH值: '7.0', 纤维成分: '竹纸，麻纤维含量5%',
      墨迹状态: '墨色稳定无洇化', 虫蛀程度: '无虫蛀',
      失败处: '无失败处，页面完整',
      有效读数: 'pH 7.0（精密pH试纸复测，中性）',
    },
  ]
}
