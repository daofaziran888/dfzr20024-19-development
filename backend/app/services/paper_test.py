"""纸页检测领域服务：pH值范围验证，关联修复工序。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PaperTestService(BaseModuleService):
    MODULE = "paper_test"
    ENTITY = "检测记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "页号", "纤维成分", "pH值", "墨迹状态", "虫蛀程度", "检测员"]
    REQUIRED_FIELDS = ["古籍编号", "页号", "pH值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交检测记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        ph_val = str(values.get("pH值", "")).strip()
        if ph_val:
            try:
                ph = float(ph_val)
                if ph < 0 or ph > 14:
                    return None, [f"pH值 {ph_val} 超出0-14有效范围，请输入正确pH值"]
                if ph < 4.0:
                    values["虫蛀程度"] = str(values.get("虫蛀程度", "")) + " [严重酸化警告]"
            except ValueError:
                return None, [f"pH值 '{ph_val}' 不是有效数字，请输入0-14之间的pH值"]
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """通用状态流转后，把「撤回记录」传播到批量抽检移送单的冲突办理。"""
        entry, message = super()._run_action(entry_id, action)
        if entry is not None and action == "撤回记录":
            # 延迟导入避免服务注册表与抽检领域之间的循环导入。
            from app.sampling import sampling_service

            sampling_service.propagate_withdrawal(
                int(entry["id"]),
                operator=str(entry.get("撤回人") or "复核员"),
                reason=str(entry.get("撤回原因") or "检测记录被撤回，关联抽检移送页进入待复核接续"),
            )
        return entry, message

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        # 统计pH异常（<5.0）的记录
        ph_abnormal = 0
        for row in rows:
            try:
                if float(str(row.get("pH值", "7"))) < 5.0:
                    ph_abnormal += 1
            except (ValueError, TypeError):
                pass
        # 关联修复工序数据
        restore_rows = store.rows("restore")
        restore_by_book = {}
        for r in restore_rows:
            bid = str(r.get("古籍编号", ""))
            restore_by_book[bid] = restore_by_book.get(bid, 0) + 1
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "ph_abnormal": ph_abnormal, "related_restore_count": sum(restore_by_book.values()),
        }