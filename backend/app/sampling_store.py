"""批量抽检聚合的持久化仓库。

抽检批次与抽检移送单以 JSON 文档存放在独立的 SQLite 库（sampling_docs 表），
与通用模块仓库的 modules 表分开：纸页检测撤回钩子可能运行在模块登记事务内部，
跨库写入不会与 modules 库的写锁互相阻塞。
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any


class SamplingStore:
    """按 (doc_type, doc_no) 存取 JSON 文档的小型仓库。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or os.environ.get("SAMPLING_DB", "runtime/sampling.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS sampling_docs ("
                "doc_type TEXT NOT NULL, "
                "doc_no TEXT NOT NULL, "
                "payload TEXT NOT NULL, "
                "updated_at TEXT NOT NULL, "
                "PRIMARY KEY (doc_type, doc_no))"
            )

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def transaction(self):
        """打开一个立即写事务，调用方在其中用 put 写入多篇文档。"""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def get(self, doc_type: str, doc_no: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT payload FROM sampling_docs WHERE doc_type=? AND doc_no=?",
                (doc_type, doc_no),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, doc_type: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT payload FROM sampling_docs WHERE doc_type=? ORDER BY rowid",
                (doc_type,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    @staticmethod
    def put(db: sqlite3.Connection, doc_type: str, doc: dict[str, Any]) -> None:
        doc_no = str(doc.get("doc_no") or doc.get("batch_no") or doc.get("transfer_no") or "")
        if not doc_no:
            raise ValueError("抽检文档缺少编号")
        updated_at = str(doc.get("updated_at") or "")
        db.execute(
            "INSERT INTO sampling_docs (doc_type, doc_no, payload, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(doc_type, doc_no) DO UPDATE SET "
            "payload=excluded.payload, updated_at=excluded.updated_at",
            (doc_type, doc_no, json.dumps(doc, ensure_ascii=False), updated_at),
        )


sampling_store = SamplingStore()
