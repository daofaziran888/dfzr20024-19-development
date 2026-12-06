"""批量抽检与抽检移送单业务测试。

覆盖任务描述的完整主线：
- BK-0001 第 1、3、5 页批量抽检（1/3 严重酸化，5 正常）；
- 逐页 pH 0-14 校验，第 3 页填 15 时合法页结果保留、第 3 页待纠正；
- 同批次断线重提只补未成功页，成功页原编号不变，不产生重复异常移送；
- 修复师领取后第 3 页被复核撤回产生冲突，其他页继续办理；
- 第 3 页凭原单的冲突态可重新核对，且不会被误记为已完成；
- 移送确认冻结当时采用的检测页与读数；撤回页不得进入新的移送申请。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)

SEED_TRANSFER_NO = "YS-20261206-BK0001-01"
SEED_BATCH_NO = "PC-20261206-BK0001-01"


def page_item(page, ph, *, fail="", reading="", level_note=""):
    return {
        "页号": str(page),
        "pH值": str(ph),
        "纤维成分": "竹纸，纤维交织正常",
        "墨迹状态": "墨色稳定",
        "虫蛀程度": "轻度虫蛀",
        "失败处": fail or f"第{page}页检测说明",
        "有效读数": reading or f"pH {ph} 实测读数",
        "检测员": "测试检测员",
        **({"备注": level_note} if level_note else {}),
    }


def batch_body(pages, batch_no=None, book="BK-0001", inspector="测试检测员"):
    body = {"book_id": book, "inspector": inspector, "items": pages}
    if batch_no:
        body["batch_no"] = batch_no
    return body


def post(path, payload):
    resp = client.post(path, json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def get(path):
    resp = client.get(path)
    assert resp.status_code == 200, resp.text
    return resp.json()


def page_of(transfer, page):
    return next(p for p in transfer["pages"] if str(p["page"]) == str(page))


def test_seed_narrative_scenario_is_present_and_conflicted():
    """内置场景：移送单已领取、未开工，第3页撤回冲突，第1页可办、第5页正常。"""
    transfers = get("/api/paper_test/transfers")["items"]
    tr = next(t for t in transfers if t["transfer_no"] == SEED_TRANSFER_NO)
    assert tr["book_id"] == "BK-0001"
    assert tr["status"] == "已领取"
    assert tr["claim"]["by"] == "张师傅"
    assert tr["confirmed_snapshot"] is None  # 尚未完成移送确认

    p1, p3, p5 = page_of(tr, 1), page_of(tr, 3), page_of(tr, 5)
    assert p1["abnormal"] is True and p1["level"] == "严重酸化"
    assert p1["task_state"] == "待开工" and p1["work"] is None
    assert p1["assignee"] == "张师傅"

    assert p3["abnormal"] is True and p3["level"] == "严重酸化"
    assert p3["task_state"] == "待复核接续"
    assert p3["conflict"]["type"] == "检测记录撤回"
    assert "孙复核" in p3["conflict"]["operator"]
    assert p3["work"] is None  # 还未逐页开工，绝不能是已完成

    assert p5["abnormal"] is False and p5["level"] == "正常"
    assert p5["task_state"] == "无需修复"
    assert p5["adopted"]["pH值"] == "7.0"

    batch = get(f"/api/paper_test/batches/{SEED_BATCH_NO}")
    states = {i["page"]: i["state"] for i in batch["items"]}
    assert states == {"1": "已登记", "3": "已撤回", "5": "已登记"}

    record3 = get(f"/api/paper_test/{p3['record_id']}")
    assert record3["status"] == "已撤回"
    assert record3["撤回人"] == "孙复核"

    claimable = get("/api/paper_test/claimable-pages?book_id=BK-0001")["items"]
    claimable_ids = {i["record_id"] for i in claimable}
    assert p3["record_id"] not in claimable_ids  # 撤回页不进入新申请可办理集合
    assert p1["record_id"] in claimable_ids


def test_batch_missing_book_and_items_rejected():
    resp = post("/api/paper_test/batch-submit",
                batch_body([page_item(1, 7.0)], book="NO-SUCH-BOOK"))
    assert resp["ok"] is False and "未找到" in resp["message"]

    resp = post("/api/paper_test/batch-submit", {"book_id": "BK-0001", "items": []})
    assert resp["ok"] is False and "页号" in resp["message"]


def _partial_invalid_ph_setup():
    """第3页 pH=15 越界：1、5页合法登记成功并保留结果，3页待纠正并给出原因。"""
    resp = post("/api/paper_test/batch-submit", batch_body([
        page_item(1, 3.1, fail="第1页严重酸化，页角掉渣", reading="pH 3.1 均值"),
        page_item(3, 15, fail="第3页严重酸化（待核）"),
        page_item(5, 7.1, fail="无", reading="pH 7.1"),
    ]))
    assert resp["ok"] is True
    assert resp["partial"] is True
    assert resp["success_count"] == 2 and resp["failed_count"] == 1

    results = {r["page"]: r for r in resp["results"]}
    assert results["1"]["ok"] is True and results["1"]["record_id"] > 0
    assert results["5"]["ok"] is True and results["5"]["record_id"] > 0
    assert results["3"]["ok"] is False and results["3"]["state"] == "待纠正"
    assert "0-14" in results["3"]["reason"] and "15" in results["3"]["reason"]

    rid1, rid5 = results["1"]["record_id"], results["5"]["record_id"]
    rec1 = get(f"/api/paper_test/{rid1}")
    rec5 = get(f"/api/paper_test/{rid5}")
    assert rec1["pH值"] == "3.1" and rec1["abnormal"] is True
    assert rec1["酸化等级"] == "严重酸化"
    assert rec5["pH值"] == "7.1" and rec5["abnormal"] is False

    batch = resp["batch"]
    item3 = next(i for i in batch["items"] if i["page"] == "3")
    assert item3["state"] == "待纠正" and item3["record_id"] is None
    assert "0-14" in item3["reason"]

    transfer = resp["transfer"]
    assert transfer is not None and transfer["status"] == "待领取"
    tpages = {p["page"] for p in transfer["pages"]}
    assert tpages == {"1", "5"}  # 待纠正的第3页尚未进入移送明细
    return resp["batch_no"], resp["transfer_no"], rid1, rid5


def test_batch_partial_invalid_ph_keeps_valid_pages():
    _partial_invalid_ph_setup()


def test_resume_same_batch_only_fills_failed_and_keeps_ids():
    """断线重提：只补第3页；1/5页编号不变；移送单唯一且明细不重复。"""
    batch_no, transfer_no, rid1, rid5 = _partial_invalid_ph_setup()

    # 只补录未成功的第3页（断线后最小重提）
    resp = post("/api/paper_test/batch-submit",
                batch_body([page_item(3, 3.4, fail="第3页严重酸化，虫蛀连片",
                                      reading="pH 3.4 复测")], batch_no=batch_no))
    assert resp["ok"] is True and resp["success_count"] == 1 and resp["failed_count"] == 0
    r3 = resp["results"][0]
    assert r3["page"] == "3" and r3["ok"] is True and r3["record_id"] > 0
    rid3 = r3["record_id"]

    batch = get(f"/api/paper_test/batches/{batch_no}")
    by_page = {i["page"]: i for i in batch["items"]}
    assert by_page["1"]["record_id"] == rid1
    assert by_page["5"]["record_id"] == rid5
    assert by_page["3"]["record_id"] == rid3
    assert by_page["3"]["state"] == "已登记"

    transfer = get(f"/api/paper_test/transfers/{transfer_no}")
    assert len(transfer["pages"]) == 3
    assert len({p["page"] for p in transfer["pages"]}) == 3  # 无重复页明细
    p3 = page_of(transfer, 3)
    assert p3["record_id"] == rid3 and p3["abnormal"] is True
    assert page_of(transfer, 1)["record_id"] == rid1
    assert page_of(transfer, 5)["record_id"] == rid5

    # 整组原样重试（模拟请求在响应前断线）：全部幂等跳过，编号不变
    retry = post("/api/paper_test/batch-submit", batch_body([
        page_item(1, 3.1), page_item(3, 3.4), page_item(5, 7.1),
    ], batch_no=batch_no))
    retry_ids = {r["page"]: r.get("record_id") for r in retry["results"]}
    assert retry_ids["1"] == rid1 and retry_ids["3"] == rid3 and retry_ids["5"] == rid5
    assert all(r.get("skipped") for r in retry["results"])

    transfers = get("/api/paper_test/transfers")["items"]
    same_batch = [t for t in transfers if t["batch_no"] == batch_no]
    assert len(same_batch) == 1  # 不产生重复异常移送单
    transfer_again = get(f"/api/paper_test/transfers/{transfer_no}")
    assert len(transfer_again["pages"]) == 3

    # 领取 → 撤回第3页（走通用动作钩子）→ 冲突传播
    claim = post(f"/api/paper_test/transfers/{transfer_no}/claim",
                {"修复师": "张师傅", "note": "测试领取"})
    assert claim["ok"] is True
    tr = claim["transfer"]
    assert tr["status"] == "已领取"
    assert page_of(tr, 1)["task_state"] == "待开工"
    assert page_of(tr, 3)["task_state"] == "待开工"

    withdraw = post(f"/api/paper_test/{rid3}/actions", {"action": "撤回记录"})
    assert withdraw["ok"] is True and withdraw["entry"]["status"] == "已撤回"

    tr = get(f"/api/paper_test/transfers/{transfer_no}")
    p3 = page_of(tr, 3)
    assert p3["task_state"] == "待复核接续"
    assert p3["conflict"]["type"] == "检测记录撤回"
    assert p3["work"] is None
    assert page_of(tr, 1)["task_state"] == "待开工"  # 其他确认异常页不受影响

    # 未解决冲突时直接开工第3页应被拒绝，且状态不变、未被误记完成
    blocked = post(f"/api/paper_test/transfers/{transfer_no}/pages/3/start",
                   {"修复师": "张师傅"})
    assert blocked["ok"] is False
    assert "冲突" in blocked["message"] and "重新核对" in blocked["message"]
    tr = get(f"/api/paper_test/transfers/{transfer_no}")
    assert page_of(tr, 3)["task_state"] == "待复核接续"

    # 第1页可正常开工并完工
    start1 = post(f"/api/paper_test/transfers/{transfer_no}/pages/1/start",
                  {"修复师": "张师傅"})
    assert start1["ok"] is True
    done1 = post(f"/api/paper_test/transfers/{transfer_no}/pages/1/complete",
                 {"修复师": "张师傅", "note": "脱酸+补洞完成"})
    assert done1["ok"] is True
    assert page_of(done1["transfer"], 1)["task_state"] == "已完成"

    # 整体确认因第3页未收口而被拒绝
    confirm_bad = post(f"/api/paper_test/transfers/{transfer_no}/confirm",
                       {"修复师": "张师傅"})
    assert confirm_bad["ok"] is False and "3" in confirm_bad["message"]

    # 第3页单独重新核对（新记录），冲突解除、恢复待开工且仍归属原领取单
    recheck = post(f"/api/paper_test/transfers/{transfer_no}/pages/3/recheck",
                   {"operator": "孙复核", "pH值": "3.8",
                    "失败处": "复测仍为严重酸化，pH 3.8", "有效读数": "pH 3.8 复核均值"})
    assert recheck["ok"] is True
    rid3_new = recheck["recheck_record_id"]
    assert rid3_new != rid3
    tr = recheck["transfer"]
    p3 = page_of(tr, 3)
    assert p3["task_state"] == "待开工" and p3["conflict"] is None
    assert p3["record_id"] == rid3_new
    assert p3["adopted"]["pH值"] == "3.8"
    assert p3["assignee"] == "张师傅"  # 凭原已领取的单保留办理资格
    assert len(p3["history"]) >= 2

    # 第3页随后开工、完工
    start3 = post(f"/api/paper_test/transfers/{transfer_no}/pages/3/start",
                  {"修复师": "张师傅", "note": "凭原领取单接续"})
    assert start3["ok"] is True
    complete3 = post(f"/api/paper_test/transfers/{transfer_no}/pages/3/complete",
                     {"修复师": "张师傅", "note": "第3页脱酸修补完成"})
    assert complete3["ok"] is True
    assert page_of(complete3["transfer"], 3)["task_state"] == "已完成"

    # 移送确认：冻结当时实际采用的检测页与读数
    confirm = post(f"/api/paper_test/transfers/{transfer_no}/confirm",
                   {"operator": "张师傅", "note": "两异常页均已修复"})
    assert confirm["ok"] is True
    tr = confirm["transfer"]
    assert tr["status"] == "已完成"
    snap = tr["confirmed_snapshot"]
    assert snap is not None
    adopted = {p["page"]: p for p in snap["pages"]}
    assert adopted["1"]["record_id"] == rid1
    assert adopted["1"]["adopted_reading"]["pH值"] == "3.1"
    assert adopted["3"]["record_id"] == rid3_new
    assert adopted["3"]["adopted_reading"]["pH值"] == "3.8"  # 实际采用重新核对读数
    assert adopted["5"]["adopted_reading"]["pH值"] == "7.1"

    # 完成后办理动作冻结
    assert post(f"/api/paper_test/transfers/{transfer_no}/pages/1/start",
                {"修复师": "张师傅"})["ok"] is False
    assert post(f"/api/paper_test/transfers/{transfer_no}/pages/3/recheck",
                {"operator": "孙复核", "pH值": "6.0"})["ok"] is False

    # 已撤回的旧第3页记录不能用于新的移送申请
    apply_bad = post("/api/paper_test/transfers/apply",
                     {"book_id": "BK-0001", "record_ids": [rid3]})
    assert apply_bad["ok"] is False and "已撤回" in apply_bad["message"]

    # 用有效异常页发起新移送申请成功
    apply_ok = post("/api/paper_test/transfers/apply",
                    {"book_id": "BK-0001", "record_ids": [rid1]})
    assert apply_ok["ok"] is True
    new_tr = apply_ok["transfer"]
    assert new_tr["status"] == "待领取"
    assert page_of(new_tr, 1)["record_id"] == rid1


def test_dedicated_withdraw_endpoint_propagates_conflict():
    """专用撤回接口带复核人与原因，同样把已领取移送单页面置为冲突。"""
    resp = post("/api/paper_test/batch-submit", batch_body([
        page_item(41, 3.6, fail="第41页严重酸化"),
    ]))
    assert resp["ok"] is True
    tn = resp["transfer_no"]
    rid = resp["results"][0]["record_id"]
    post(f"/api/paper_test/transfers/{tn}/claim", {"修复师": "李师傅"})

    withdrawn = post(f"/api/paper_test/records/{rid}/withdraw",
                     {"operator": "周复核", "reason": "读数存疑，撤回待核"})
    assert withdrawn["ok"] is True
    assert tn in withdrawn["affected_transfers"]
    rec = get(f"/api/paper_test/{rid}")
    assert rec["status"] == "已撤回" and rec["撤回人"] == "周复核"

    tr = get(f"/api/paper_test/transfers/{tn}")
    p = page_of(tr, 41)
    assert p["task_state"] == "待复核接续"
    assert "读数存疑" in p["conflict"]["reason"]
    assert p["conflict"]["operator"] == "周复核"


def test_conflict_page_can_start_with_explicit_acknowledgement():
    """冲突页可勾选知悉后凭原领取单接续开工，但必须显式确认。"""
    resp = post("/api/paper_test/batch-submit", batch_body([
        page_item(42, 3.3, fail="第42页严重酸化"),
    ]))
    tn = resp["transfer_no"]
    rid = resp["results"][0]["record_id"]
    post(f"/api/paper_test/transfers/{tn}/claim", {"修复师": "王师傅"})
    post(f"/api/paper_test/records/{rid}/withdraw",
         {"operator": "赵复核", "reason": "需复核"})

    blocked = post(f"/api/paper_test/transfers/{tn}/pages/42/start",
                   {"修复师": "王师傅"})
    assert blocked["ok"] is False
    started = post(f"/api/paper_test/transfers/{tn}/pages/42/start",
                   {"修复师": "王师傅", "acknowledge_conflict": True,
                    "note": "已知悉撤回，凭原领取单开工"})
    assert started["ok"] is True
    tr = started["transfer"]
    p = page_of(tr, 42)
    assert p["task_state"] == "进行中"
    assert p["conflict"]["acknowledged"] is True
    assert p["work"]["started_by"] == "王师傅"
