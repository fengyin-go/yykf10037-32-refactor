"""关联查询收拢后的回归测试。

覆盖需求中的关键口径：
- 灾害影响链的模块顺序、对象编号、已关联记录数量口径不变；
- 影响链与“按记录找关联”共用同一份关联依据；
- 读取影响链时插入一次确认响应，只呈现配对完整的版本；
- 凭关联依据办理时先核对对象仍属于该灾害，无效引用保留原位置；
- 无引用的手工记录仍可独立使用。
"""
from __future__ import annotations

import threading
import unittest

from app import relations
from app.services import service_for
from app.services.orchestrator import (
    _next_id,
    get_event_impact,
    on_disaster_event_confirmed,
)
from app.store import store


class StoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        store.reset()

    def tearDown(self) -> None:
        store.reset()


class TestImpactChainUnchanged(StoreTestCase):
    def test_seed_impact_chain_matches_frozen_expectation(self):
        """东南沿海台风的模块顺序、对象编号、计数口径与重构前一致。"""
        impact = get_event_impact(1)
        self.assertEqual(impact["灾害事件"], "东南沿海台风暴雨")
        expected_order = [
            ("队伍调度", 2),
            ("物资调配", 2),
            ("搜救跟踪", 3),
            ("医疗救治", 3),
            ("通信保障", 1),
            ("灾民安置", 2),
            ("损失评估", 2),
            ("恢复重建", 2),
            ("志愿者调配", 2),
            ("预警发布", 1),
            ("区域巡逻", 3),
            ("社会捐赠", 2),
            ("避难场所", 2),
            ("交通调度", 3),
            ("善后工作", 2),
            ("技术支撑", 2),
            ("对外联络", 2),
        ]
        self.assertEqual(
            [(m["module"], m["count"]) for m in impact["关联模块"]],
            expected_order,
        )
        self.assertEqual(impact["总关联记录数"], 36)

        search = next(m for m in impact["关联模块"] if m["module"] == "搜救跟踪")
        self.assertEqual([e["id"] for e in search["entries"]], [1, 2, 4])
        self.assertEqual(
            [e["标识"] for e in search["entries"]],
            ["福州市鼓楼区东街口", "厦门市集美区城中村", "福州市台江区中亭街"],
        )

    def test_event_with_no_related_records(self):
        impact = get_event_impact(3)
        self.assertEqual(impact["关联模块"], [])
        self.assertEqual(impact["总关联记录数"], 0)

    def test_shared_implementation_between_chain_and_record_lookup(self):
        """影响链与按记录找关联必须使用同一份模块顺序与引用口径。"""
        impact = get_event_impact(1)
        for module in impact["关联模块"]:
            for entry in module["entries"]:
                self.assertEqual(entry["模块键"], module["module_key"])
                self.assertEqual(entry["关联依据"]["记录编号"], entry["id"])
                self.assertEqual(entry["关联依据"]["引用字段"], "disaster_event_id")
                self.assertEqual(entry["关联依据"]["引用编号"], 1)

    def test_missing_event(self):
        self.assertIn("error", get_event_impact(999))


class TestRecordAssociations(StoreTestCase):
    def test_search_rescue_both_directions(self):
        result = store.record_associations("search_rescue", 1)
        upstream = {item["模块键"]: item for item in result["上游关联"]}
        self.assertEqual(set(upstream), {"disaster_event", "team_deploy"})
        self.assertEqual(upstream["disaster_event"]["id"], 1)
        self.assertEqual(upstream["team_deploy"]["id"], 1)
        # 没有模块引用搜救记录本身
        self.assertEqual(result["关联模块"], [])
        self.assertEqual(result["总关联记录数"], 0)

    def test_downstream_associations_have_basis(self):
        result = store.record_associations("disaster_event", 1)
        modules = {m["module_key"]: m for m in result["关联模块"]}
        self.assertIn("search_rescue", modules)
        entry = modules["search_rescue"]["entries"][0]
        self.assertEqual(entry["关联依据"]["引用模块键"], "disaster_event")
        self.assertEqual(entry["关联依据"]["引用编号"], 1)
        self.assertEqual(entry["原记录"]["模块键"], "search_rescue")
        self.assertEqual(entry["原记录"]["记录编号"], entry["id"])

    def test_manual_record_without_references(self):
        """无引用的手工记录仍可独立查询与使用。"""
        service = service_for("search_rescue")
        entry, missing = service.create_entry({
            "搜救区域": "手工登记区域",
            "搜救对象": "手工登记对象",
            "搜救状态": "草稿",
        })
        self.assertEqual(missing, [])
        result = store.record_associations("search_rescue", int(entry["id"]))
        self.assertEqual(result["上游关联"], [])
        self.assertEqual(result["关联模块"], [])
        self.assertEqual(result["总关联记录数"], 0)
        # 也不会出现在任何灾害事件的影响链里
        impact = get_event_impact(1)
        for module in impact["关联模块"]:
            self.assertNotIn(entry["id"], [e["id"] for e in module["entries"]])


class TestConcurrentConfirm(StoreTestCase):
    def test_impact_never_shows_half_written_pair(self):
        """读取过程中插入一次确认响应：影响链只能看到配对完整的版本。"""
        before = store.version
        observed: list[tuple[int, int, int]] = []
        started = threading.Event()
        release = threading.Event()

        def reader() -> None:
            started.set()
            release.wait(timeout=5)
            impact = get_event_impact(1)
            deploy = next(m for m in impact["关联模块"] if m["module_key"] == "team_deploy")
            alloc = next(m for m in impact["关联模块"] if m["module_key"] == "material_alloc")
            observed.append((deploy["count"], alloc["count"], impact["读取版本"]))

        def writer() -> None:
            started.wait(timeout=5)
            on_disaster_event_confirmed(1)
            release.set()

        reader_thread = threading.Thread(target=reader)
        writer_thread = threading.Thread(target=writer)
        reader_thread.start()
        writer_thread.start()
        reader_thread.join(timeout=5)
        writer_thread.join(timeout=5)

        self.assertEqual(len(observed), 1)
        deploy_count, alloc_count, version = observed[0]
        # 种子数据里两者都各 2 条；确认响应后各加 1。
        self.assertEqual(deploy_count - alloc_count, 0, "配对状态不完整")
        self.assertIn((deploy_count, alloc_count), {(2, 2), (3, 3)})
        if deploy_count == 2:
            self.assertEqual(version, before)
        else:
            self.assertGreater(version, before)

    def test_confirmed_action_is_atomic(self):
        """确认响应的状态流转与两张配套记录处于同一个版本。"""
        before = store.version
        service = service_for("disaster_event")
        entry, message = service.run_action(1, "确认响应")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "处置中")
        self.assertIn("跨模块联动", message)
        self.assertEqual(store.version, before + 1)
        impact = get_event_impact(1)
        self.assertEqual(impact["读取版本"], store.version)
        deploy = next(m for m in impact["关联模块"] if m["module_key"] == "team_deploy")
        alloc = next(m for m in impact["关联模块"] if m["module_key"] == "material_alloc")
        self.assertEqual(deploy["count"], 3)
        self.assertEqual(alloc["count"], 3)
        # 新记录带关联依据，可回查原记录
        new_deploy = deploy["entries"][-1]
        self.assertEqual(new_deploy["关联依据"]["引用编号"], 1)
        self.assertEqual(new_deploy["原记录"]["模块键"], "team_deploy")

    def test_new_pair_ids_are_contiguous(self):
        before_deploy = _next_id("team_deploy")
        before_alloc = _next_id("material_alloc")
        on_disaster_event_confirmed(1)
        self.assertEqual(store.find("team_deploy", before_deploy)["disaster_event_id"], 1)
        self.assertEqual(store.find("material_alloc", before_alloc)["disaster_event_id"], 1)


class TestBasisValidation(StoreTestCase):
    def _search_basis(self) -> dict:
        impact = get_event_impact(1)
        search = next(m for m in impact["关联模块"] if m["module_key"] == "search_rescue")
        return search["entries"][0]["关联依据"]

    def test_valid_basis(self):
        check = store.validate_basis(
            self._search_basis(), expected_module="search_rescue", expected_source_id=1)
        self.assertTrue(check["有效"])
        self.assertEqual(check["原位置"], {
            "模块键": "search_rescue", "模块": "搜救跟踪", "记录编号": 1})

    def test_invalid_basis_keeps_original_position(self):
        """搜救对象已改挂到别的灾害后，依据不再有效，但原位置仍可回查。"""
        basis = self._search_basis()
        store.find("search_rescue", 1)["disaster_event_id"] = 2
        check = store.validate_basis(
            basis, expected_module="search_rescue", expected_source_id=1)
        self.assertFalse(check["有效"])
        self.assertIn("不再引用", check["原因"])
        self.assertEqual(check["原位置"]["模块键"], "search_rescue")
        self.assertEqual(check["原位置"]["记录编号"], 1)
        self.assertEqual(check["引用位置"]["记录编号"], 1)

    def test_missing_target_keeps_original_position(self):
        basis = dict(self._search_basis(), 引用编号=999)
        store.find("search_rescue", 1)["disaster_event_id"] = 999
        check = store.validate_basis(
            basis, expected_module="search_rescue", expected_source_id=1)
        self.assertFalse(check["有效"])
        self.assertIn("被引用记录", check["原因"])
        self.assertEqual(check["原位置"]["记录编号"], 1)
        self.assertEqual(check["引用位置"]["记录编号"], 999)
        self.assertIsNone(check["被引用记录"])

    def test_wrong_record_for_basis(self):
        check = store.validate_basis(
            self._search_basis(), expected_module="search_rescue", expected_source_id=2)
        self.assertFalse(check["有效"])
        self.assertEqual(check["原位置"]["记录编号"], 1)

    def test_action_by_basis_rejects_invalid_reference(self):
        """凭依据办理时先核对象仍属于该灾害；无效引用返回原位置且不改状态。"""
        from app.routers.resource import run_action_by_basis
        from app.schemas import BasisPayload

        basis = self._search_basis()
        store.find("search_rescue", 1)["disaster_event_id"] = 2
        result = run_action_by_basis(
            "search_rescue", 1,
            BasisPayload(basis=basis, action="确认进度"),
        )
        self.assertFalse(result.ok)
        self.assertIn("关联依据无效", result.message)
        self.assertEqual(result.basis_check["原位置"]["记录编号"], 1)
        self.assertEqual(store.find("search_rescue", 1)["status"], "搜救中")

    def test_action_by_basis_applies_to_selected_record(self):
        """同名事件不会误挂：凭依据只改依据指向的那条记录。"""
        from app.routers.resource import run_action_by_basis
        from app.schemas import BasisPayload

        # 造两起同名事件与同名搜救对象，验证只按编号办理。
        duplicate = dict(store.find("disaster_event", 1),
                        id=99, 灾害名称="东南沿海台风暴雨", status="处置中")
        store.rows("disaster_event").append(duplicate)
        another = dict(store.find("search_rescue", 1),
                       id=98, disaster_event_id=99, 搜救对象="被困居民", status="搜救中")
        store.rows("search_rescue").append(another)

        basis = self._search_basis()
        result = run_action_by_basis(
            "search_rescue", 1,
            BasisPayload(basis=basis, action="确认进度"),
        )
        self.assertTrue(result.ok)
        self.assertEqual(store.find("search_rescue", 1)["status"], "待确认")
        self.assertEqual(store.find("search_rescue", 98)["status"], "搜救中")
        self.assertEqual(store.find("disaster_event", 99)["status"], "处置中")


class TestRelationRegistry(StoreTestCase):
    def test_module_order_is_the_single_source(self):
        self.assertEqual(
            [ref.key for ref in relations.MODULE_REFS],
            ["team_deploy", "material_alloc", "search_rescue", "first_aid",
             "comm_tower", "affiliate", "damage", "restore", "volunteer",
             "warning", "patrol", "donation", "shelter", "transport",
             "aftermath", "training", "tech_support", "liaison"],
        )

    def test_overview_cross_ref_count_unchanged(self):
        """概览“跨模块关联”计数口径不变。"""
        snapshot = store.snapshot()["tables"]
        manual = 0
        for rows in snapshot.values():
            for row in rows:
                for field in ("disaster_event_id", "team_deploy_id", "damage_id",
                              "warning_id", "supply_station_id"):
                    if field in row and row[field] is not None:
                        manual += 1
        cards = {c["label"]: c["value"] for c in store.overview()["cards"]}
        self.assertEqual(cards["跨模块关联"], manual)


if __name__ == "__main__":
    unittest.main()
