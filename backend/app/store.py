"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
支持跨模块数据关联查询。

并发约定
--------
一次业务动作（例如「确认响应」同时写队伍调度和物资调配）必须放在
``store.transaction()`` 里；关联查询使用 ``store.snapshot()`` 在同一个
版本上读取全部模块。这样另一个窗口正在写入时，影响链要么看到动作前的
完整版本，要么看到动作后的完整版本，不会只看到“配对写了一半”的结果。
"""
from __future__ import annotations

import copy
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from app.seed import SEED_ROWS
from app import relations

Snapshot = dict[str, Any]


class Store:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._version = 0
        self._txn_depth = 0
        self._tables: dict[str, list[dict[str, Any]]] = {}
        self._load_seed()

    def _load_seed(self) -> None:
        with self._lock:
            self._tables = {
                name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
            }
            self._version = 0

    def reset(self) -> None:
        """恢复到示例数据；供测试和本地演示重新开始。"""
        self._load_seed()

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """把一次跨模块写入包成原子操作，结束后推进版本号。

        使用可重入锁：领域服务里嵌套调用编排函数时不会自我阻塞。
        只有最外层事务结束时才推进版本号，嵌套事务不会切出中间版本。
        """
        with self._lock:
            self._txn_depth += 1
            try:
                yield
            finally:
                self._txn_depth -= 1
                if self._txn_depth == 0:
                    self._version += 1

    def snapshot(self) -> Snapshot:
        """在锁内复制全部表并记录版本，供一次关联查询统一读取。"""
        with self._lock:
            return {
                "version": self._version,
                "tables": {
                    name: [copy.deepcopy(row) for row in rows]
                    for name, rows in self._tables.items()
                },
            }

    def module_names(self) -> list[str]:
        with self._lock:
            return sorted(self._tables)

    def rows(self, module: str) -> list[dict[str, Any]]:
        with self._lock:
            return self._tables.setdefault(module, [])

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        with self._lock:
            for row in self.rows(module):
                if int(row.get("id", 0)) == entry_id:
                    return row
            return None

    def summarize(self, module: str) -> dict[str, Any]:
        """返回模块的一个快速摘要，含按状态的分布。"""
        with self._lock:
            rows = list(self.rows(module))
        by_status: dict[str, int] = {}
        for row in rows:
            s = row.get("status", "未知")
            by_status[s] = by_status.get(s, 0) + 1
        return {
            "module": module,
            "total": len(rows),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "by_status": by_status,
        }

    def find_by_ref(self, module: str, ref_field: str, ref_id: int) -> list[dict[str, Any]]:
        """按外部引用字段查找关联记录。

        例如 find_by_ref("team_deploy", "disaster_event_id", 1)
        返回所有关联到灾害事件1的队伍调度记录。
        """
        with self._lock:
            if module not in self._tables:
                return []
            return [r for r in self._tables[module] if r.get(ref_field) == ref_id]

    def event_impact(self, event_id: int) -> dict[str, Any]:
        """灾害事件影响链，读取版本内的一致快照。"""
        snapshot = self.snapshot()
        result = relations.event_impact(event_id, snapshot["tables"])
        if "error" not in result:
            result["读取版本"] = snapshot["version"]
        return result

    def record_associations(self, module: str, record_id: int) -> dict[str, Any]:
        """按记录找关联（上下行 + 关联依据），同样读取一致快照。"""
        snapshot = self.snapshot()
        result = relations.record_associations(module, record_id, snapshot["tables"])
        if "error" not in result:
            result["读取版本"] = snapshot["version"]
        return result

    def validate_basis(self, record_basis: dict[str, Any], **expected: Any) -> dict[str, Any]:
        """核对一份关联依据是否仍然成立，返回原位置。"""
        return relations.validate_basis(record_basis, self.snapshot()["tables"], **expected)

    def overview(self) -> dict[str, object]:
        modules: list[dict[str, object]] = []
        for name in self.module_names():
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "记录总数", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常记录", "value": sum(int(item["abnormal"]) for item in modules)},
            {"label": "活跃灾害事件", "value": sum(
                1 for r in self.rows("disaster_event") if r.get("status") == "处置中")},
            {"label": "跨模块关联", "value": self._count_cross_refs()},
        ]
        return {"cards": cards, "modules": modules}

    def _count_cross_refs(self) -> int:
        """统计跨模块引用字段的总数；口径与关联查询共用同一份引用清单。"""
        return relations.count_references(self.snapshot()["tables"])


store = Store()