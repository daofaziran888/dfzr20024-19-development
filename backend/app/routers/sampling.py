"""批量抽检路由：批次登记/补录、移送单列表与领取、逐页办理、撤回联动、重新核对。

所有业务判断都在 app.sampling.SamplingService 中，路由只做参数接收与结果透传，
与统一资源路由的约定一致：业务失败也返回 HTTP 200 + {"ok": false, ...}。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.sampling import sampling_service

router = APIRouter(prefix="/api", tags=["批量抽检"])


class BatchSubmitBody(BaseModel):
    batch_no: str | None = None
    book_id: str | None = None
    古籍编号: str | None = None
    inspector: str | None = None
    检测员: str | None = None
    remark: str | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)
    pages: list[dict[str, Any]] = Field(default_factory=list)


class ClaimBody(BaseModel):
    operator: str | None = None
    修复师: str | None = None
    note: str | None = None
    remark: str | None = None


class PageActionBody(BaseModel):
    operator: str | None = None
    修复师: str | None = None
    note: str | None = None
    remark: str | None = None
    acknowledge_conflict: bool = False
    values: dict[str, Any] = Field(default_factory=dict)
    # 重新核对时也允许把读数直接放在顶层
    pH值: str | None = None
    失败处: str | None = None
    有效读数: str | None = None


class WithdrawBody(BaseModel):
    operator: str | None = None
    复核员: str | None = None
    reason: str | None = None
    撤回原因: str | None = None


class ApplyTransferBody(BaseModel):
    book_id: str | None = None
    古籍编号: str | None = None
    operator: str | None = None
    修复师: str | None = None
    record_ids: list[int] = Field(default_factory=list)
    pages: list[str] = Field(default_factory=list)


def _operator(body: BaseModel) -> str:
    return str(getattr(body, "operator", None) or getattr(body, "修复师", None)
               or getattr(body, "复核员", None) or "").strip()


# ---------------------------------------------------------------- 批次
@router.get("/paper_test/batches")
def list_batches() -> dict[str, Any]:
    items = sampling_service.list_batches()
    return {"items": items, "total": len(items)}


@router.get("/paper_test/batches/{batch_no}")
def get_batch(batch_no: str) -> dict[str, Any]:
    batch = sampling_service.get_batch(batch_no)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"抽检批次 {batch_no} 不存在")
    return batch


@router.post("/paper_test/batch-submit")
@router.post("/paper_test/batches")
def submit_batch(body: BatchSubmitBody) -> dict[str, Any]:
    return sampling_service.submit_batch(body.model_dump(exclude_none=True))


@router.get("/paper_test/book-pages")
def book_page_options(book_id: str = "") -> dict[str, Any]:
    return sampling_service.book_page_options(book_id)


# ---------------------------------------------------------------- 移送单
@router.get("/paper_test/transfers")
def list_transfers() -> dict[str, Any]:
    items = sampling_service.list_transfers()
    return {"items": items, "total": len(items)}


@router.get("/paper_test/claimable-pages")
def claimable_pages(book_id: str | None = None) -> dict[str, Any]:
    return sampling_service.claimable_pages(book_id)


@router.post("/paper_test/transfers/apply")
def apply_transfer(body: ApplyTransferBody) -> dict[str, Any]:
    return sampling_service.apply_transfer(body.model_dump(exclude_none=True))


@router.get("/paper_test/transfers/{transfer_no}")
def get_transfer(transfer_no: str) -> dict[str, Any]:
    transfer = sampling_service.get_transfer(transfer_no)
    if transfer is None:
        raise HTTPException(status_code=404, detail=f"抽检移送单 {transfer_no} 不存在")
    return transfer


@router.post("/paper_test/transfers/{transfer_no}/claim")
def claim_transfer(transfer_no: str, body: ClaimBody) -> dict[str, Any]:
    return sampling_service.claim_transfer(
        transfer_no, operator=_operator(body), note=body.note or body.remark or "")


@router.post("/paper_test/transfers/{transfer_no}/pages/{page}/start")
def start_page(transfer_no: str, page: str, body: PageActionBody) -> dict[str, Any]:
    return sampling_service.start_page(
        transfer_no, page, operator=_operator(body),
        note=body.note or body.remark or "",
        acknowledge_conflict=body.acknowledge_conflict,
    )


@router.post("/paper_test/transfers/{transfer_no}/pages/{page}/complete")
def complete_page(transfer_no: str, page: str, body: PageActionBody) -> dict[str, Any]:
    return sampling_service.complete_page(
        transfer_no, page, operator=_operator(body),
        note=body.note or body.remark or "",
    )


@router.post("/paper_test/transfers/{transfer_no}/pages/{page}/recheck")
def recheck_page(transfer_no: str, page: str, body: PageActionBody) -> dict[str, Any]:
    values = dict(body.values or {})
    for key in ("pH值", "失败处", "有效读数"):
        value = getattr(body, key, None)
        if value:
            values[key] = value
    return sampling_service.recheck_page(
        transfer_no, page, values=values, operator=_operator(body),
    )


@router.post("/paper_test/transfers/{transfer_no}/confirm")
def confirm_transfer(transfer_no: str, body: PageActionBody) -> dict[str, Any]:
    return sampling_service.confirm_transfer(
        transfer_no, operator=_operator(body), note=body.note or body.remark or "")


# ---------------------------------------------------------------- 撤回
@router.post("/paper_test/records/{record_id}/withdraw")
def withdraw_record(record_id: int, body: WithdrawBody) -> dict[str, Any]:
    return sampling_service.withdraw_paper_record(
        record_id,
        operator=_operator(body),
        reason=body.reason or body.撤回原因 or "",
    )
