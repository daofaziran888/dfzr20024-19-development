"""批量抽检领域服务。

业务主线：

1. 检测员在登记窗对同一古籍多选页号，一次提交整组抽检 → 生成「抽检批次」与
   「抽检移送单」，每个页号一条独立纸页检测记录，可逐页展开。
2. 每个页号分别执行 pH 0~14 范围校验：单页非法（如第 3 页填 15）只把该页置为
   「待纠正」并写明原因，同批合法页照常落库、编号稳定，办理结果完整保留。
3. 同一批次号断线后重提（或客户端整组重试）按页号幂等：已登记页沿用原检测记录
   编号，只补录未成功页；移送单按批次复用，绝不重复建单、不产生重复异常移送明细。
4. 修复师从移送列表领取移送单后，按具体异常页逐页开工、完工；移送确认时冻结
   「当时实际采用的检测页与读数」快照，之后不可改写。
5. 复核员撤回某页结果时，若该页已在已领取的移送单上且未完工，该页进入
   「待复核接续」冲突态：其他确认异常页不受影响可继续办理；冲突页凭原已领取的单
   明确开工资格，可单独「重新核对」生成新记录，或显式知悉冲突后凭原单接续开工；
   任何情况下都不会被误记为已完成。已撤回记录不会出现在新的移送申请可办理集合中。
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from app.sampling_store import sampling_store
from app.store import store

BATCH_DOC = "batch"
TRANSFER_DOC = "transfer"

# pH 分级阈值（与纸页检测服务的酸化预警口径一致）
PH_MIN = 0.0
PH_MAX = 14.0
SEVERE_ACID_PH = 4.0   # pH < 4 严重酸化
ACID_PH = 5.5          # pH < 5.5 酸化（异常，需移送修复）

TRANSFER_STATUS_ORDER = ["待领取", "已领取", "处理中", "已完成"]
TASK_PENDING = "待开工"
TASK_RUNNING = "进行中"
TASK_DONE = "已完成"
TASK_CONFLICT = "待复核接续"
TASK_NORMAL = "无需修复"

# 叙事场景的固定编号与时间（与任务描述的 BK-0001 第 1、3、5 页一致）
SEED_BATCH_NO = "PC-20261206-BK0001-01"
SEED_TRANSFER_NO = "YS-20261206-BK0001-01"
SEED_BATCH_TIME = "2026-12-06 09:10:00"
SEED_TRANSFER_TIME = "2026-12-06 09:20:00"
SEED_CLAIM_TIME = "2026-12-06 09:40:00"
SEED_WITHDRAW_TIME = "2026-12-06 10:05:00"
SEED_REVIEWER = "孙复核"
SEED_RESTORER = "张师傅"
SEED_INSPECTOR = "赵明辉"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def page_key(raw: Any) -> str:
    """把「3」「第3页」「 ３ 」等写法归一成可比较的页号键。"""
    text = str(raw if raw is not None else "").strip()
    text = text.removeprefix("第").removesuffix("页").strip()
    if text.isdigit():
        return str(int(text))
    return text


def gen_no(prefix: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:6].upper()}"


def evaluate_ph(raw: Any) -> tuple[float | None, str | None, bool, str | None]:
    """逐页 pH 校验与分级。

    返回 (ph, 等级, 是否异常, 错误信息)。校验失败时 ph 可能有值但等级为 None。
    """
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None, None, False, "pH值不能为空，请填写0-14之间的有效读数"
    try:
        ph = float(text)
    except ValueError:
        return None, None, False, f"pH值 '{text}' 不是有效数字，请输入0-14之间的pH值"
    if math.isnan(ph) or ph < PH_MIN or ph > PH_MAX:
        return ph, None, False, f"pH值 {text} 超出0-14有效范围，请输入正确pH值（0至14）"
    if ph < SEVERE_ACID_PH:
        return ph, "严重酸化", True, None
    if ph < ACID_PH:
        return ph, "酸化", True, None
    return ph, "正常", False, None


def _payload_snapshot(item: dict[str, Any], inspector: str) -> dict[str, str]:
    """抽取一页提交数据中需要随批次/移送保留的字段。"""
    fields = [
        "页号", "pH值", "纤维成分", "墨迹状态", "虫蛀程度",
        "失败处", "有效读数", "检测员", "备注",
    ]
    snap: dict[str, str] = {}
    for field in fields:
        value = item.get(field)
        if value is None:
            # 兼容英文键
            alias = {"page": "页号", "ph": "pH值", "failure": "失败处", "reading": "有效读数"}.get(field)
            value = item.get(alias) if alias else None
        if value is not None and str(value).strip():
            snap[field] = str(value).strip()
    if not snap.get("检测员") and inspector:
        snap["检测员"] = inspector
    return snap


def build_paper_record(
    next_id: int,
    *,
    book_id: str,
    page: str,
    item: dict[str, Any],
    inspector: str,
    batch_no: str,
    level: str,
    abnormal: bool,
    status: str = "已确认",
) -> dict[str, Any]:
    """按纸页检测模块的字段口径构造一条检测记录（额外保留批量抽检扩展字段）。"""
    ph_text = str(item.get("pH值") if item.get("pH值") is not None else item.get("ph", "")).strip()
    worm = str(item.get("虫蛀程度", "") or "")
    if level == "严重酸化" and "[严重酸化警告]" not in worm:
        worm = f"{worm} [严重酸化警告]".strip()
    record = {
        "id": next_id,
        "status": status,
        "pending": False,
        "abnormal": bool(abnormal),
        "古籍编号": book_id,
        "页号": page,
        "纤维成分": str(item.get("纤维成分", "") or ""),
        "pH值": ph_text,
        "墨迹状态": str(item.get("墨迹状态", "") or ""),
        "虫蛀程度": worm,
        "检测员": str(item.get("检测员", "") or inspector or ""),
        # 批量抽检扩展信息（通用列表会原样返回，工作台表格只渲染标准字段）
        "来源": "批量抽检",
        "批次号": batch_no,
        "酸化等级": level or "",
        "失败处": str(item.get("失败处", "") or item.get("failure", "") or ""),
        "有效读数": str(item.get("有效读数", "") or item.get("reading", "") or ""),
    }
    return record


def reading_snapshot(
    *, page: str, record_id: int | None, item: dict[str, Any] | None,
    payload: dict[str, str] | None, level: str | None, inspector: str, at: str,
) -> dict[str, Any]:
    """固化一页「实际采用的检测页与读数」。"""
    data = dict(payload or {})
    if item:
        data.update({k: str(v).strip() for k, v in item.items() if v is not None and str(v).strip()})
    ph = data.get("pH值", "")
    if level is None:
        _, level, _, _ = evaluate_ph(ph)
    return {
        "页号": page,
        "检测记录编号": record_id,
        "pH值": ph,
        "酸化等级": level or "未判定",
        "纤维成分": data.get("纤维成分", ""),
        "墨迹状态": data.get("墨迹状态", ""),
        "虫蛀程度": data.get("虫蛀程度", ""),
        "失败处": data.get("失败处", ""),
        "有效读数": data.get("有效读数", ""),
        "检测员": data.get("检测员", inspector or ""),
        "采样时间": at,
    }


class SamplingService:
    """批量抽检 / 抽检移送单的全部领域逻辑。"""

    def __init__(self) -> None:
        self.store = sampling_store
        self.ensure_seed_scenario()

    # ------------------------------------------------------------------ 查询
    def list_batches(self) -> list[dict[str, Any]]:
        docs = self.store.list(BATCH_DOC)
        return sorted(docs, key=lambda b: str(b.get("created_at", "")), reverse=True)

    def get_batch(self, batch_no: str) -> dict[str, Any] | None:
        return self.store.get(BATCH_DOC, batch_no)

    def list_transfers(self) -> list[dict[str, Any]]:
        docs = self.store.list(TRANSFER_DOC)
        return sorted(docs, key=lambda t: str(t.get("created_at", "")), reverse=True)

    def get_transfer(self, transfer_no: str) -> dict[str, Any] | None:
        return self.store.get(TRANSFER_DOC, transfer_no)

    def book_page_options(self, book_id: str) -> dict[str, Any]:
        """登记窗的本册页号候选：扫描批页数 + 已登记过的检测页。"""
        book_id = str(book_id or "").strip()
        page_count = 0
        for row in store.rows("scan_batch"):
            if str(row.get("古籍编号", "")) == book_id:
                try:
                    page_count = max(page_count, int(str(row.get("扫描页数", "0"))))
                except ValueError:
                    continue
        known: list[dict[str, Any]] = []
        for row in store.rows("paper_test"):
            if str(row.get("古籍编号", "")) != book_id:
                continue
            try:
                ph = float(str(row.get("pH值", "")))
            except (ValueError, TypeError):
                ph = None
            known.append({
                "页号": row.get("页号"),
                "record_id": row.get("id"),
                "pH值": row.get("pH值"),
                "status": row.get("status"),
                "酸化等级": row.get("酸化等级") or (
                    "严重酸化" if ph is not None and ph < SEVERE_ACID_PH
                    else "酸化" if ph is not None and ph < ACID_PH else "正常"
                ),
            })
        known.sort(key=lambda x: page_key(x["页号"]))
        return {"book_id": book_id, "page_count": page_count, "known_pages": known}

    def claimable_pages(self, book_id: str | None = None) -> dict[str, Any]:
        """新移送申请可办理的异常页：必须是当前有效（未撤回）的异常检测记录。"""
        linked: dict[int, str] = {}
        for tr in self.list_transfers():
            for page in tr.get("pages", []):
                rid = page.get("record_id")
                if isinstance(rid, int):
                    linked[rid] = tr["transfer_no"]
        items: list[dict[str, Any]] = []
        for row in store.rows("paper_test"):
            if str(row.get("status", "")) == "已撤回":
                continue  # 撤回页不得在新的移送申请中继续显示可办理
            if book_id and str(row.get("古籍编号", "")) != str(book_id).strip():
                continue
            try:
                ph = float(str(row.get("pH值", "")))
            except (ValueError, TypeError):
                ph = None
            level = row.get("酸化等级") or (
                "严重酸化" if ph is not None and ph < SEVERE_ACID_PH
                else "酸化" if ph is not None and ph < ACID_PH else "正常"
            )
            abnormal = bool(row.get("abnormal")) or level in ("严重酸化", "酸化")
            if not abnormal:
                continue
            items.append({
                "record_id": row["id"],
                "古籍编号": row.get("古籍编号"),
                "页号": row.get("页号"),
                "pH值": row.get("pH值"),
                "酸化等级": level,
                "失败处": row.get("失败处", ""),
                "有效读数": row.get("有效读数", ""),
                "检测员": row.get("检测员", ""),
                "status": row.get("status"),
                "linked_transfer": linked.get(int(row["id"])),
            })
        return {"items": items, "total": len(items)}

    # ------------------------------------------------------------ 批量登记
    def submit_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload = payload or {}
        book_id = str(payload.get("book_id") or payload.get("古籍编号") or "").strip()
        if not book_id:
            return {"ok": False, "message": "缺少必填字段：古籍编号", "results": [],
                    "success_count": 0, "failed_count": 0}
        book_rows = [r for r in store.rows("book") if str(r.get("馆藏编号", "")) == book_id]
        if not book_rows:
            return {"ok": False,
                    "message": f"古籍编号 {book_id} 在古籍登记中未找到，请先登记古籍",
                    "results": [], "success_count": 0, "failed_count": 0}

        inspector = str(payload.get("inspector") or payload.get("检测员") or "").strip()
        remark = str(payload.get("remark") or "").strip()
        raw_items = payload.get("items")
        if raw_items is None:
            raw_items = payload.get("pages")
        if not isinstance(raw_items, list) or not raw_items:
            return {"ok": False, "message": "请至少多选一个本册页号，并逐页填写检测读数",
                    "results": [], "success_count": 0, "failed_count": 0}

        batch_no = str(payload.get("batch_no") or payload.get("batchNo") or "").strip()
        batch = self.get_batch(batch_no) if batch_no else None
        if batch is None:
            batch_no = batch_no or gen_no("PC")
            batch = {
                "doc_no": batch_no,
                "batch_no": batch_no,
                "book_id": book_id,
                "inspector": inspector,
                "remark": remark,
                "created_at": now_text(),
                "updated_at": now_text(),
                "items": [],
                "transfer_no": None,
                "status": "抽检登记中",
            }
        else:
            batch["updated_at"] = now_text()
            if inspector:
                batch["inspector"] = inspector
            if remark:
                batch["remark"] = remark
            batch["book_id"] = book_id

        item_index = {it["page"]: it for it in batch["items"]}
        results: list[dict[str, Any]] = []
        processed: list[tuple[dict[str, Any], dict[str, Any] | None, str]] = []

        # 所有合法页在同一个模块事务内落库，编号连续且稳定。
        with store.edit("paper_test"):
            rows = store.rows("paper_test")
            next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            for raw in raw_items:
                if not isinstance(raw, dict):
                    continue
                page = page_key(raw.get("页号") if raw.get("页号") is not None else raw.get("page"))
                if not page:
                    results.append({"page": "", "ok": False, "state": "待纠正",
                                    "reason": "页号不能为空", "message": "存在未填写页号的条目，已跳过"})
                    continue
                ph_raw = raw.get("pH值") if raw.get("pH值") is not None else raw.get("ph")
                _ph, level, abnormal, err = evaluate_ph(ph_raw)
                old = item_index.get(page)
                old_record = store.find("paper_test", old["record_id"]) if old and old.get("record_id") else None

                # 幂等：同批次同页已成功登记且记录仍有效 → 原编号不变，直接跳过。
                if (old and old.get("state") == "已登记" and old.get("record_id")
                        and old_record is not None and old_record.get("status") != "已撤回"):
                    results.append({
                        "page": page, "ok": True, "skipped": True,
                        "record_id": int(old["record_id"]), "state": "已登记",
                        "level": old.get("level"), "abnormal": old.get("abnormal", False),
                        "message": f"第{page}页此前已登记（检测记录 #{old['record_id']}），沿用原编号，不重复登记",
                    })
                    processed.append((old, None, "skip"))
                    continue

                if err:
                    item = old or {"page": page, "record_id": None, "prior_record_ids": []}
                    if old is None:
                        batch["items"].append(item)
                        item_index[page] = item
                    item["state"] = "待纠正"
                    item["reason"] = err
                    item["level"] = level or "输入无效"
                    item["abnormal"] = False
                    item["last_payload"] = _payload_snapshot(raw, inspector or batch.get("inspector", ""))
                    item["attempts"] = int(item.get("attempts", 0)) + 1
                    item["updated_at"] = now_text()
                    results.append({
                        "page": page, "ok": False, "state": "待纠正", "reason": err,
                        "message": f"第{page}页待纠正：{err}",
                    })
                    processed.append((item, None, "fail"))
                    continue

                record = build_paper_record(
                    next_id, book_id=book_id, page=page, item=raw,
                    inspector=inspector or str(batch.get("inspector", "")),
                    batch_no=batch_no, level=level or "正常", abnormal=abnormal,
                )
                next_id += 1
                rows.append(record)

                item = old or {"page": page, "record_id": None, "prior_record_ids": []}
                if old is None:
                    batch["items"].append(item)
                    item_index[page] = item
                if item.get("record_id") and item["record_id"] != record["id"]:
                    item.setdefault("prior_record_ids", []).append(int(item["record_id"]))
                item["state"] = "已登记"
                item["reason"] = None
                item["record_id"] = record["id"]
                item["level"] = level
                item["abnormal"] = abnormal
                item["last_payload"] = _payload_snapshot(raw, inspector or str(batch.get("inspector", "")))
                item["attempts"] = int(item.get("attempts", 0)) + 1
                item["updated_at"] = now_text()
                results.append({
                    "page": page, "ok": True, "record_id": record["id"], "state": "已登记",
                    "level": level, "abnormal": abnormal,
                    "message": f"第{page}页登记成功：{level}，检测记录编号 #{record['id']}",
                })
                processed.append((item, record, "ok"))

        success = [r for r in results if r.get("ok")]
        failed = [r for r in results if not r.get("ok")]

        # 批次与移送单在同一采样库事务内落库；移送单按批次唯一复用。
        transfer = self.get_transfer(batch["transfer_no"]) if batch.get("transfer_no") else None
        created_transfer = False
        if transfer is None and any(it["state"] == "已登记" for it in batch["items"]):
            transfer_no = gen_no("YS")
            transfer = {
                "doc_no": transfer_no,
                "transfer_no": transfer_no,
                "batch_no": batch_no,
                "book_id": book_id,
                "title": f"{book_id} 批量抽检移送单（第{'、'.join(self._registered_pages(batch))}页）",
                "created_by": batch.get("inspector", ""),
                "created_at": now_text(),
                "updated_at": now_text(),
                "status": "待领取",
                "claim": None,
                "pages": [],
                "confirmed_snapshot": None,
            }
            batch["transfer_no"] = transfer_no
            created_transfer = True
        elif transfer is not None:
            transfer["updated_at"] = now_text()

        if transfer is not None:
            self._sync_transfer_pages(transfer, batch, processed)
            batch["status"] = "已形成抽检移送单" if transfer["status"] == "待领取" else transfer["status"]

        with self.store.transaction() as db:
            self.store.put(db, BATCH_DOC, batch)
            if transfer is not None:
                self.store.put(db, TRANSFER_DOC, transfer)

        if not success:
            message = f"批次 {batch_no} 本次没有页登记成功：" + "；".join(r["message"] for r in failed)
            ok = False
        elif failed:
            message = (
                f"批次 {batch_no} 已部分受理：{len(success)} 页登记成功并保留办理结果，"
                f"{len(failed)} 页待纠正（可凭批次号补录，成功页编号不变）。"
            )
            ok = True
        else:
            message = (
                f"批次 {batch_no} 的 {len(success)} 个页号全部登记成功"
                + (f"，已生成抽检移送单 {transfer['transfer_no']}" if created_transfer else
                   f"，沿用移送单 {transfer['transfer_no']}" if transfer else "")
                + "。"
            )
            ok = True

        return {
            "ok": ok,
            "message": message,
            "batch_no": batch_no,
            "transfer_no": batch.get("transfer_no"),
            "partial": bool(success and failed),
            "success_count": len(success),
            "failed_count": len(failed),
            "results": results,
            "batch": self.get_batch(batch_no),
            "transfer": self.get_transfer(batch["transfer_no"]) if batch.get("transfer_no") else None,
        }

    @staticmethod
    def _registered_pages(batch: dict[str, Any]) -> list[str]:
        return [str(it["page"]) for it in batch["items"] if it.get("state") == "已登记"]

    def _sync_transfer_pages(
        self, transfer: dict[str, Any], batch: dict[str, Any],
        processed: list[tuple[dict[str, Any], dict[str, Any] | None, str]],
    ) -> None:
        """把批次中已登记页同步到移送单：新页追加为办理项，绝不按页号重复建项。"""
        existing = {str(p["page"]): p for p in transfer["pages"]}
        claim_by = (transfer.get("claim") or {}).get("by")
        for item, record, kind in processed:
            page = str(item["page"])
            if kind == "fail" or item.get("state") != "已登记":
                continue
            payload = item.get("last_payload") or {}
            snap = reading_snapshot(
                page=page, record_id=int(item["record_id"]), item=None, payload=payload,
                level=item.get("level"), inspector=str(batch.get("inspector", "")), at=now_text(),
            )
            page_doc = existing.get(page)
            if page_doc is None:
                page_doc = {
                    "page": page,
                    "record_id": int(item["record_id"]),
                    "abnormal": bool(item.get("abnormal")),
                    "level": item.get("level") or "正常",
                    "snapshot": snap,
                    "adopted": dict(snap),
                    "task_state": TASK_PENDING if item.get("abnormal") else TASK_NORMAL,
                    "assignee": claim_by if transfer.get("claim") else None,
                    "conflict": None,
                    "work": None,
                    "recheck": None,
                    "history": [{
                        "kind": "抽检登记", "record_id": int(item["record_id"]),
                        "at": snap["采样时间"], "snapshot": dict(snap),
                    }],
                }
                transfer["pages"].append(page_doc)
                existing[page] = page_doc
                continue
            # 已存在的移送页：仅当批次补录产生了新检测记录时追加历史并更新当前记录指针。
            if record is not None and page_doc.get("record_id") != record["id"]:
                page_doc.setdefault("history", []).append({
                    "kind": "批次补录", "record_id": page_doc.get("record_id"),
                    "at": now_text(), "note": "原记录被替换",
                })
                page_doc["record_id"] = record["id"]
                page_doc["adopted"] = dict(snap)
                page_doc["level"] = item.get("level") or page_doc.get("level")
                page_doc["abnormal"] = bool(item.get("abnormal"))
                page_doc["history"].append({
                    "kind": "批次补录登记", "record_id": record["id"],
                    "at": now_text(), "snapshot": dict(snap),
                })
                if page_doc.get("task_state") == TASK_CONFLICT:
                    # 批次补录给出了新读数，仍保留冲突态，由移送单上的重新核对/接续动作收口。
                    page_doc["conflict"] = page_doc.get("conflict") or {
                        "type": "检测记录撤回", "at": now_text(),
                        "reason": "原检测记录已撤回，批次补录了新记录，需在移送单确认接续方式",
                    }

    # ------------------------------------------------------------ 移送办理
    def _find_transfer_page(
        self, transfer_no: str, page: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
        transfer = self.get_transfer(transfer_no)
        if transfer is None:
            return None, None, f"抽检移送单 {transfer_no} 不存在"
        key = page_key(page)
        page_doc = next((p for p in transfer["pages"] if page_key(p.get("page")) == key), None)
        if page_doc is None:
            return transfer, None, f"移送单 {transfer_no} 中没有第 {page} 页的抽检记录"
        return transfer, page_doc, None

    @staticmethod
    def _result(ok: bool, message: str, transfer: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
        data: dict[str, Any] = {"ok": ok, "message": message, "transfer": transfer}
        data.update(extra)
        return data

    def claim_transfer(self, transfer_no: str, operator: str, note: str = "") -> dict[str, Any]:
        transfer = self.get_transfer(transfer_no)
        if transfer is None:
            return self._result(False, f"抽检移送单 {transfer_no} 不存在", None)
        if transfer["status"] == "已完成":
            return self._result(False, f"移送单 {transfer_no} 已完成确认并冻结快照，不能再领取", transfer)
        if transfer["status"] != "待领取" or transfer.get("claim"):
            claim = transfer.get("claim") or {}
            return self._result(
                False,
                f"移送单 {transfer_no} 已由修复师「{claim.get('by', '未知')}」于 {claim.get('at', '')} 领取，不能重复领取",
                transfer,
            )
        op = (operator or "").strip() or "修复师"
        at = now_text()
        transfer["claim"] = {"by": op, "at": at, "note": (note or "").strip()}
        transfer["status"] = "已领取"
        abnormal_count = 0
        for page in transfer["pages"]:
            if page.get("abnormal") and page.get("task_state") == TASK_PENDING:
                page["assignee"] = op
                abnormal_count += 1
        transfer["updated_at"] = at
        with self.store.transaction() as db:
            self.store.put(db, TRANSFER_DOC, transfer)
        return self._result(
            True,
            f"移送单 {transfer_no} 已由 {op} 领取，共 {abnormal_count} 个异常页可逐页开工"
            f"（撤回冲突页会单独标注，不影响其他页办理）。",
            transfer,
        )

    def start_page(
        self, transfer_no: str, page: str, operator: str,
        note: str = "", acknowledge_conflict: bool = False,
    ) -> dict[str, Any]:
        transfer, page_doc, error = self._find_transfer_page(transfer_no, page)
        if error:
            return self._result(False, error, transfer)
        assert transfer is not None and page_doc is not None
        if transfer["status"] == "已完成":
            return self._result(False, f"移送单 {transfer_no} 已完成确认，办理结果已冻结", transfer)
        if transfer["status"] == "待领取":
            return self._result(False, f"移送单 {transfer_no} 尚未被修复师领取，请先办理领取", transfer)
        if not page_doc.get("abnormal"):
            return self._result(False, f"第{page_doc['page']}页判定为正常，无需修复工序", transfer)
        if page_doc["task_state"] == TASK_DONE:
            return self._result(False, f"第{page_doc['page']}页已完工确认，不能重复开工", transfer)
        if page_doc["task_state"] == TASK_RUNNING:
            return self._result(True, f"第{page_doc['page']}页已在开工中，请勿重复操作", transfer)
        if page_doc["task_state"] == TASK_CONFLICT and not acknowledge_conflict:
            conflict = page_doc.get("conflict") or {}
            return self._result(
                False,
                f"第{page_doc['page']}页原检测结果已被复核员撤回（{conflict.get('operator', '复核员')}："
                f"{conflict.get('reason', '记录撤回')}），与领取办理发生冲突。该页凭原领取单仍具备开工资格，"
                f"可先「重新核对」，或勾选知悉冲突后「凭原单接续开工」；当前不会被当作已完成。",
                transfer, conflict_page=page_doc,
            )
        op = (operator or "").strip() or (transfer.get("claim") or {}).get("by", "修复师")
        page_doc["task_state"] = TASK_RUNNING
        work = page_doc.get("work") or {}
        work.update({
            "started_at": now_text(),
            "started_by": op,
            "start_note": (note or "").strip(),
        })
        page_doc["work"] = work
        if page_doc.get("conflict"):
            page_doc["conflict"]["acknowledged"] = bool(acknowledge_conflict)
            if acknowledge_conflict:
                page_doc["conflict"]["acknowledged_at"] = now_text()
                page_doc["conflict"]["acknowledged_by"] = op
        transfer["status"] = "处理中"
        transfer["updated_at"] = now_text()
        with self.store.transaction() as db:
            self.store.put(db, TRANSFER_DOC, transfer)
        prefix = "已凭原领取单知悉撤回冲突并" if acknowledge_conflict else ""
        return self._result(True, f"第{page_doc['page']}页{prefix}开工（开工修复师：{op}）", transfer)

    def complete_page(
        self, transfer_no: str, page: str, operator: str, note: str = "",
    ) -> dict[str, Any]:
        transfer, page_doc, error = self._find_transfer_page(transfer_no, page)
        if error:
            return self._result(False, error, transfer)
        assert transfer is not None and page_doc is not None
        if transfer["status"] == "已完成":
            return self._result(False, f"移送单 {transfer_no} 已完成确认，快照已冻结", transfer)
        if page_doc["task_state"] == TASK_DONE:
            return self._result(True, f"第{page_doc['page']}页已完工，无需重复提交", transfer)
        if page_doc["task_state"] == TASK_CONFLICT:
            return self._result(
                False,
                f"第{page_doc['page']}页处于撤回冲突待复核状态，不能直接记为完工；"
                f"请先重新核对或凭原单接续开工。",
                transfer,
            )
        if page_doc["task_state"] != TASK_RUNNING:
            return self._result(False, f"第{page_doc['page']}页尚未逐页开工，请先执行开工", transfer)
        op = (operator or "").strip() or (page_doc.get("work") or {}).get("started_by") \
            or (transfer.get("claim") or {}).get("by", "修复师")
        work = page_doc.get("work") or {}
        work.update({
            "completed_at": now_text(),
            "completed_by": op,
            "complete_note": (note or "").strip(),
        })
        page_doc["work"] = work
        page_doc["task_state"] = TASK_DONE
        transfer["updated_at"] = now_text()
        with self.store.transaction() as db:
            self.store.put(db, TRANSFER_DOC, transfer)
        return self._result(True, f"第{page_doc['page']}页修复完工，等待移送单整体确认", transfer)

    def recheck_page(
        self, transfer_no: str, page: str, values: dict[str, Any], operator: str,
    ) -> dict[str, Any]:
        """冲突页单独办理重新核对：生成一条新的纸页检测记录并接续办理资格。"""
        transfer, page_doc, error = self._find_transfer_page(transfer_no, page)
        if error:
            return self._result(False, error, transfer)
        assert transfer is not None and page_doc is not None
        if transfer["status"] == "已完成":
            return self._result(False, f"移送单 {transfer_no} 已完成确认，历史读数已冻结；"
                                       f"如需重新核对请新建抽检批次", transfer)
        values = values or {}
        ph_raw = values.get("pH值") if values.get("pH值") is not None else values.get("ph")
        _ph, level, abnormal, err = evaluate_ph(ph_raw)
        if err:
            return self._result(False, f"重新核对未通过：{err}", transfer)
        op = (operator or "").strip() or SEED_REVIEWER
        batch = self.get_batch(transfer["batch_no"]) if transfer.get("batch_no") else None
        batch_no = transfer.get("batch_no") or gen_no("PC")
        with store.edit("paper_test"):
            rows = store.rows("paper_test")
            next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            record = build_paper_record(
                next_id, book_id=transfer["book_id"], page=str(page_doc["page"]),
                item=values, inspector=op, batch_no=batch_no,
                level=level or "正常", abnormal=abnormal, status="已确认",
            )
            record["核对类型"] = "移送冲突重新核对"
            record["原检测记录"] = page_doc.get("record_id")
            rows.append(record)
            new_rid = record["id"]
            snap = reading_snapshot(
                page=str(page_doc["page"]), record_id=new_rid, item=None,
                payload=_payload_snapshot(values, op), level=level, inspector=op, at=now_text(),
            )

        page_doc.setdefault("history", []).append({
            "kind": "重新核对", "record_id": page_doc.get("record_id"),
            "at": now_text(), "by": op,
            "snapshot": page_doc.get("adopted") or page_doc.get("snapshot"),
        })
        page_doc["record_id"] = new_rid
        page_doc["adopted"] = dict(snap)
        page_doc["level"] = level
        page_doc["abnormal"] = abnormal
        page_doc["recheck"] = {
            "record_id": new_rid, "at": now_text(), "by": op,
            "level": level, "snapshot": dict(snap),
        }
        page_doc["conflict"] = None
        # 若开工信息已存在（撤回发生在开工后），回到进行中；否则回到待开工。
        if (page_doc.get("work") or {}).get("started_at") and not (page_doc.get("work") or {}).get("completed_at"):
            page_doc["task_state"] = TASK_RUNNING
        else:
            page_doc["task_state"] = TASK_PENDING if abnormal else TASK_NORMAL
        page_doc["assignee"] = (transfer.get("claim") or {}).get("by") or page_doc.get("assignee")

        if batch is not None:
            for item in batch.get("items", []):
                if page_key(item.get("page")) == page_key(page_doc["page"]):
                    item["record_id"] = new_rid
                    item["state"] = "已登记"
                    item["reason"] = None
                    item["level"] = level
                    item["abnormal"] = abnormal
                    item["last_payload"] = _payload_snapshot(values, op)
                    item["updated_at"] = now_text()
            batch["updated_at"] = now_text()

        transfer["updated_at"] = now_text()
        with self.store.transaction() as db:
            self.store.put(db, TRANSFER_DOC, transfer)
            if batch is not None:
                self.store.put(db, BATCH_DOC, batch)
        if abnormal:
            msg = (f"第{page_doc['page']}页重新核对完成：{level}（pH {snap['pH值']}），"
                   f"新检测记录 #{new_rid}；撤回冲突已解除，该页凭原领取单恢复待开工资格。")
        else:
            msg = (f"第{page_doc['page']}页重新核对完成：结果为正常（pH {snap['pH值']}），"
                   f"新检测记录 #{new_rid}；该页不再属于异常修复项。")
        return self._result(True, msg, transfer, recheck_record_id=new_rid)

    def confirm_transfer(self, transfer_no: str, operator: str, note: str = "") -> dict[str, Any]:
        """移送确认：校验全部异常页完工，并冻结实际采用的检测页与读数。"""
        transfer = self.get_transfer(transfer_no)
        if transfer is None:
            return self._result(False, f"抽检移送单 {transfer_no} 不存在", None)
        if transfer["status"] == "已完成" and transfer.get("confirmed_snapshot"):
            return self._result(True, f"移送单 {transfer_no} 已完成确认，快照保持不变", transfer)
        if transfer["status"] == "待领取":
            return self._result(False, "移送单尚未被修复师领取，不能办理移送确认", transfer)
        abnormal_pages = [p for p in transfer.get("pages", []) if p.get("abnormal")]
        unfinished = [str(p["page"]) for p in abnormal_pages if p.get("task_state") != TASK_DONE]
        if unfinished:
            return self._result(
                False,
                f"还有异常页未完工（第 {'、'.join(unfinished)} 页）；全部异常页完工后才能做移送确认。"
                f"撤回冲突页需先重新核对或凭原单接续开工并完工，不能跳过。",
                transfer,
            )
        op = (operator or "").strip() or (transfer.get("claim") or {}).get("by", "修复师")
        snapshot_pages = []
        for p in transfer["pages"]:
            adopted = p.get("adopted") or p.get("snapshot") or {}
            snapshot_pages.append({
                "page": p["page"],
                "record_id": p.get("record_id"),
                "abnormal": bool(p.get("abnormal")),
                "task_state": p.get("task_state"),
                "adopted_reading": {
                    "pH值": adopted.get("pH值"),
                    "酸化等级": adopted.get("酸化等级"),
                    "失败处": adopted.get("失败处"),
                    "有效读数": adopted.get("有效读数"),
                    "纤维成分": adopted.get("纤维成分"),
                    "墨迹状态": adopted.get("墨迹状态"),
                    "虫蛀程度": adopted.get("虫蛀程度"),
                    "检测员": adopted.get("检测员"),
                },
                "work": p.get("work"),
            })
        transfer["confirmed_snapshot"] = {
            "confirmed_at": now_text(),
            "confirmed_by": op,
            "note": (note or "").strip(),
            "transfer_no": transfer_no,
            "batch_no": transfer.get("batch_no"),
            "book_id": transfer.get("book_id"),
            "pages": snapshot_pages,
        }
        transfer["status"] = "已完成"
        transfer["updated_at"] = now_text()
        with self.store.transaction() as db:
            self.store.put(db, TRANSFER_DOC, transfer)
        return self._result(
            True,
            f"移送单 {transfer_no} 已完成移送确认，{len(snapshot_pages)} 个检测页及其实际采用读数已冻结留档。",
            transfer,
        )

    # ------------------------------------------------------------ 撤回联动
    def withdraw_paper_record(
        self, record_id: int, operator: str = "", reason: str = "",
    ) -> dict[str, Any]:
        """复核员撤回一条纸页检测记录，并把冲突传播到已领取的移送单。"""
        op = (operator or "").strip() or SEED_REVIEWER
        why = (reason or "").strip() or "复核员撤回该页检测结果，需重新核对"
        with store.edit("paper_test"):
            record = store.find("paper_test", record_id)
            if record is None:
                return {"ok": False, "message": f"检测记录 {record_id} 不存在或已归档",
                        "record": None, "affected_transfers": []}
            record["status"] = "已撤回"
            record["pending"] = True
            record["abnormal"] = True
            record["撤回人"] = op
            record["撤回原因"] = why
            record["撤回时间"] = now_text()
            page = record.get("页号")
        affected = self.propagate_withdrawal(record_id, op, why)
        return {
            "ok": True,
            "message": f"检测记录 #{record_id}（第{page}页）已被 {op} 撤回；"
                       + (f"关联移送单 {'、'.join(affected)} 的对应页已标记为待复核接续。" if affected
                          else "当前没有关联的已办理移送单。"),
            "record": record,
            "affected_transfers": affected,
        }

    def propagate_withdrawal(self, record_id: int, operator: str = "", reason: str = "") -> list[str]:
        """把检测记录撤回事件传播到批次项与移送单页面（供通用撤回动作钩子调用）。"""
        op = operator or "复核员"
        why = reason or "检测记录被复核撤回，需重新核对"
        affected: list[str] = []
        for tr in self.store.list(TRANSFER_DOC):
            changed = False
            for p in tr.get("pages", []):
                if p.get("record_id") != record_id:
                    continue
                if not p.get("abnormal"):
                    continue
                if p.get("task_state") == TASK_DONE:
                    # 已完工/已确认的历史快照保留，只标注源记录事后撤回。
                    p["source_withdrawn_after_complete"] = True
                    p["withdraw_note"] = f"{op} 于 {now_text()} 撤回源记录：{why}"
                else:
                    p["task_state"] = TASK_CONFLICT
                    p["conflict"] = {
                        "type": "检测记录撤回",
                        "record_id": record_id,
                        "operator": op,
                        "reason": why,
                        "at": now_text(),
                    }
                changed = True
            if changed:
                tr["updated_at"] = now_text()
                with self.store.transaction() as db:
                    self.store.put(db, TRANSFER_DOC, tr)
                affected.append(tr["transfer_no"])

        for batch in self.store.list(BATCH_DOC):
            changed = False
            for item in batch.get("items", []):
                if item.get("record_id") == record_id and item.get("state") != "已撤回":
                    item["state"] = "已撤回"
                    item["reason"] = why
                    item["updated_at"] = now_text()
                    changed = True
            if changed:
                batch["updated_at"] = now_text()
                with self.store.transaction() as db:
                    self.store.put(db, BATCH_DOC, batch)
        return affected

    # ------------------------------------------------------------ 新移送申请
    def apply_transfer(self, payload: dict[str, Any]) -> dict[str, Any]:
        """从当前有效异常检测记录新建移送申请；已撤回记录一律拒绝、不可办理。"""
        payload = payload or {}
        book_id = str(payload.get("book_id") or payload.get("古籍编号") or "").strip()
        operator = str(payload.get("operator") or payload.get("修复师") or payload.get("created_by") or "").strip()
        record_ids = payload.get("record_ids") or []
        pages = payload.get("pages") or []
        if not book_id:
            return self._result(False, "缺少必填字段：古籍编号", None)

        rows = store.rows("paper_test")
        selected: list[dict[str, Any]] = []
        rejected: list[dict[str, str]] = []
        wanted_ids = {int(x) for x in record_ids if str(x).isdigit()}
        wanted_pages = {page_key(x) for x in pages if str(x).strip()}
        for row in rows:
            if str(row.get("古籍编号", "")) != book_id:
                continue
            rid = int(row["id"])
            key = page_key(row.get("页号"))
            matched = rid in wanted_ids or key in wanted_pages or (not wanted_ids and not wanted_pages)
            if not matched:
                continue
            if str(row.get("status", "")) == "已撤回":
                rejected.append({"page": str(row.get("页号")), "record_id": rid,
                                 "reason": "该页检测记录已被复核撤回，不能在新的移送申请中办理"})
                continue
            try:
                ph = float(str(row.get("pH值", "")))
            except (ValueError, TypeError):
                ph = None
            level = row.get("酸化等级") or (
                "严重酸化" if ph is not None and ph < SEVERE_ACID_PH
                else "酸化" if ph is not None and ph < ACID_PH else "正常"
            )
            if not (bool(row.get("abnormal")) or level in ("严重酸化", "酸化")):
                continue
            selected.append((row, level))  # type: ignore[arg-type]

        if rejected and not selected:
            return self._result(
                False,
                "所选页均为已撤回记录，不能创建新的移送申请："
                + "；".join(f"第{r['page']}页(#{r['record_id']}) {r['reason']}" for r in rejected),
                None, rejected=rejected,
            )
        if not selected:
            return self._result(False, "没有可移送的有效异常检测页（已撤回页不会进入新申请）", None,
                                rejected=rejected)

        batch_no = gen_no("PC")
        transfer_no = gen_no("YS")
        at = now_text()
        batch_items = []
        page_docs = []
        for row, level in selected:
            page = page_key(row.get("页号"))
            snap = reading_snapshot(
                page=page, record_id=int(row["id"]), item=None,
                payload={k: str(row.get(k, "")) for k in
                         ("pH值", "纤维成分", "墨迹状态", "虫蛀程度", "失败处", "有效读数", "检测员")
                         if row.get(k) is not None},
                level=str(level), inspector=str(row.get("检测员", "")), at=at,
            )
            batch_items.append({
                "page": page, "state": "已登记", "record_id": int(row["id"]),
                "reason": None, "level": level, "abnormal": True,
                "last_payload": snap, "attempts": 1, "created_at": at, "updated_at": at,
                "source_record": True,
            })
            page_docs.append({
                "page": page, "record_id": int(row["id"]), "abnormal": True, "level": level,
                "snapshot": snap, "adopted": dict(snap),
                "task_state": TASK_PENDING, "assignee": None, "conflict": None,
                "work": None, "recheck": None,
                "history": [{"kind": "移送申请引用", "record_id": int(row["id"]), "at": at}],
            })
        batch = {
            "doc_no": batch_no, "batch_no": batch_no, "book_id": book_id,
            "inspector": operator, "remark": "由有效异常检测记录发起的新移送申请",
            "created_at": at, "updated_at": at, "items": batch_items,
            "transfer_no": transfer_no, "status": "已形成抽检移送单", "source": "移送申请",
        }
        transfer = {
            "doc_no": transfer_no, "transfer_no": transfer_no, "batch_no": batch_no,
            "book_id": book_id,
            "title": f"{book_id} 异常页移送申请单（第{'、'.join(p['page'] for p in page_docs)}页）",
            "created_by": operator, "created_at": at, "updated_at": at,
            "status": "待领取", "claim": None, "pages": page_docs, "confirmed_snapshot": None,
            "source": "移送申请",
        }
        with self.store.transaction() as db:
            self.store.put(db, BATCH_DOC, batch)
            self.store.put(db, TRANSFER_DOC, transfer)
        msg = f"已创建新的移送申请 {transfer_no}，含 {len(page_docs)} 个有效异常页"
        if rejected:
            msg += "；已自动排除撤回页：" + "、".join(f"第{r['page']}页" for r in rejected)
        return self._result(True, msg, transfer, batch=batch, rejected=rejected)

    # ------------------------------------------------------------ 场景种子
    def ensure_seed_scenario(self) -> None:
        """幂等植入任务描述的标准场景：BK-0001 第 1/3/5 页抽检。

        1、3 页严重酸化，5 页正常；移送单已被张师傅领取但未逐页开工；
        第 3 页随后被复核员孙复核撤回，形成领取/撤回冲突。
        """
        if self.store.get(BATCH_DOC, SEED_BATCH_NO) is not None:
            return

        spec = [
            {
                "page": "1", "status": "已确认", "level": "严重酸化", "abnormal": True,
                "pH值": "3.2", "纤维成分": "竹纸，纤维交织松散，麻纤维约3%",
                "墨迹状态": "墨色发灰，页角墨迹轻微洇散", "虫蛀程度": "轻度虫蛀，虫孔约8处",
                "失败处": "第1页整页严重酸化：pH 3.2，纸面发黄发脆，页角掉渣、书口碎裂",
                "有效读数": "pH 3.2（便携pH计；页心3.3/页角3.1两次测点均值）",
            },
            {
                "page": "3", "status": "已撤回", "level": "严重酸化", "abnormal": True,
                "pH值": "3.5", "纤维成分": "竹纸，楮皮掺入约10%",
                "墨迹状态": "墨色稳定，局部有褐变", "虫蛀程度": "中度虫蛀，面积约12%",
                "失败处": "第3页严重酸化：pH 3.5，页边脆化，虫蛀孔连片",
                "有效读数": "pH 3.5（登记时便携pH计读数；复核现场复测存在偏差，已撤回待核对）",
                "withdraw_reason": "复核员孙复核抽测发现第3页pH读数与现场复测偏差较大，且失败处描述与实物不完全相符，撤回该页结果，待单独重新核对",
            },
            {
                "page": "5", "status": "已确认", "level": "正常", "abnormal": False,
                "pH值": "7.0", "纤维成分": "竹纸，麻纤维含量5%",
                "墨迹状态": "墨色稳定无洇化", "虫蛀程度": "无虫蛀",
                "失败处": "无失败处，页面完整",
                "有效读数": "pH 7.0（精密pH试纸复测，中性）",
            },
        ]

        record_ids: dict[str, int] = {}
        with store.edit("paper_test"):
            rows = store.rows("paper_test")
            existing = {page_key(r.get("页号")): int(r["id"])
                        for r in rows if r.get("批次号") == SEED_BATCH_NO}
            next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            for s in spec:
                key = page_key(s["page"])
                if key in existing:
                    record_ids[key] = existing[key]
                    continue
                record = build_paper_record(
                    next_id, book_id="BK-0001", page=key, item=s,
                    inspector=SEED_INSPECTOR, batch_no=SEED_BATCH_NO,
                    level=s["level"], abnormal=s["abnormal"], status=s["status"],
                )
                if s["status"] == "已撤回":
                    record["撤回人"] = SEED_REVIEWER
                    record["撤回原因"] = s["withdraw_reason"]
                    record["撤回时间"] = SEED_WITHDRAW_TIME
                rows.append(record)
                record_ids[key] = record["id"]
                next_id += 1

        def seed_snap(s: dict[str, Any], rid: int) -> dict[str, Any]:
            return reading_snapshot(
                page=page_key(s["page"]), record_id=rid, item=s, payload=None,
                level=s["level"], inspector=SEED_INSPECTOR, at=SEED_BATCH_TIME,
            )

        s1, s3, s5 = spec
        rid1, rid3, rid5 = record_ids["1"], record_ids["3"], record_ids["5"]
        snap1, snap3, snap5 = seed_snap(s1, rid1), seed_snap(s3, rid3), seed_snap(s5, rid5)

        batch_items = [
            {
                "page": "1", "state": "已登记", "record_id": rid1, "reason": None,
                "level": "严重酸化", "abnormal": True, "attempts": 1,
                "last_payload": {k: str(s1[k]) for k in
                                 ("pH值", "纤维成分", "墨迹状态", "虫蛀程度", "失败处", "有效读数")},
                "created_at": SEED_BATCH_TIME, "updated_at": SEED_BATCH_TIME,
            },
            {
                "page": "3", "state": "已撤回", "record_id": rid3,
                "reason": s3["withdraw_reason"], "level": "严重酸化", "abnormal": True,
                "attempts": 1,
                "last_payload": {k: str(s3[k]) for k in
                                 ("pH值", "纤维成分", "墨迹状态", "虫蛀程度", "失败处", "有效读数")},
                "created_at": SEED_BATCH_TIME, "updated_at": SEED_WITHDRAW_TIME,
            },
            {
                "page": "5", "state": "已登记", "record_id": rid5, "reason": None,
                "level": "正常", "abnormal": False, "attempts": 1,
                "last_payload": {k: str(s5[k]) for k in
                                 ("pH值", "纤维成分", "墨迹状态", "虫蛀程度", "失败处", "有效读数")},
                "created_at": SEED_BATCH_TIME, "updated_at": SEED_BATCH_TIME,
            },
        ]
        batch = {
            "doc_no": SEED_BATCH_NO, "batch_no": SEED_BATCH_NO,
            "book_id": "BK-0001", "inspector": SEED_INSPECTOR,
            "remark": "同册批量抽检演示批次：第1、3页严重酸化，第5页正常",
            "created_at": SEED_BATCH_TIME, "updated_at": SEED_WITHDRAW_TIME,
            "items": batch_items, "transfer_no": SEED_TRANSFER_NO,
            "status": "冲突办理中",
        }

        transfer_pages = [
            {
                "page": "1", "record_id": rid1, "abnormal": True, "level": "严重酸化",
                "snapshot": snap1, "adopted": dict(snap1),
                "task_state": TASK_PENDING, "assignee": SEED_RESTORER,
                "conflict": None, "work": None, "recheck": None,
                "history": [{"kind": "抽检登记", "record_id": rid1, "at": SEED_BATCH_TIME}],
            },
            {
                "page": "3", "record_id": rid3, "abnormal": True, "level": "严重酸化",
                "snapshot": snap3, "adopted": dict(snap3),
                "task_state": TASK_CONFLICT, "assignee": SEED_RESTORER,
                "conflict": {
                    "type": "检测记录撤回", "record_id": rid3,
                    "operator": f"{SEED_REVIEWER}（复核员）",
                    "reason": s3["withdraw_reason"], "at": SEED_WITHDRAW_TIME,
                },
                "work": None, "recheck": None,
                "history": [
                    {"kind": "抽检登记", "record_id": rid3, "at": SEED_BATCH_TIME},
                    {"kind": "复核撤回", "record_id": rid3, "at": SEED_WITHDRAW_TIME,
                     "by": SEED_REVIEWER},
                ],
            },
            {
                "page": "5", "record_id": rid5, "abnormal": False, "level": "正常",
                "snapshot": snap5, "adopted": dict(snap5),
                "task_state": TASK_NORMAL, "assignee": None,
                "conflict": None, "work": None, "recheck": None,
                "history": [{"kind": "抽检登记", "record_id": rid5, "at": SEED_BATCH_TIME}],
            },
        ]
        transfer = {
            "doc_no": SEED_TRANSFER_NO, "transfer_no": SEED_TRANSFER_NO,
            "batch_no": SEED_BATCH_NO, "book_id": "BK-0001",
            "title": "BK-0001《大般若波罗蜜多经卷第一百三十四》批量抽检移送单（第1、3、5页）",
            "created_by": SEED_INSPECTOR, "created_at": SEED_TRANSFER_TIME,
            "updated_at": SEED_WITHDRAW_TIME,
            "status": "已领取",
            "claim": {
                "by": SEED_RESTORER, "at": SEED_CLAIM_TIME,
                "note": "凭单领取第1、3页两个严重酸化异常页；第5页正常存档，暂不修复",
            },
            "pages": transfer_pages,
            "confirmed_snapshot": None,
        }
        with self.store.transaction() as db:
            self.store.put(db, BATCH_DOC, batch)
            self.store.put(db, TRANSFER_DOC, transfer)


sampling_service = SamplingService()
