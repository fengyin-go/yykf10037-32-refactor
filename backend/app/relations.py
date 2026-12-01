"""跨模块关联的唯一实现：影响链、按记录找关联、关联依据明细都走这里。

之前有两套规则：``orchestrator.get_event_impact`` 里写死了一份模块顺序，
``store.find_by_ref`` / ``_count_cross_refs`` 里又写了一份引用字段清单。
两套规则一旦分叉，影响链和“按记录找关联”就会给出不同的计数和顺序。
本模块只做纯数据计算，不碰全局仓库，因此可以被 store 和 services 同时复用。

关联依据（basis）
-----------------
每条关联都带一份 ``关联依据``，说明这条记录为什么出现在这里：

    {
      "模块键": "search_rescue",      # 来源记录所在模块
      "模块": "搜救跟踪",
      "记录编号": 1,                   # 来源记录编号（原位置）
      "引用字段": "disaster_event_id", # 来源记录上的引用字段
      "引用模块键": "disaster_event",  # 被引用的模块
      "引用编号": 1                    # 被引用的记录编号
    }

经办人后续要办某条记录时，凭这份依据回查原模块原编号，而不是按名称匹配；
即使两次读取看到不同版本，依据里的原位置也不会变。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

EVENT_MODULE = "disaster_event"
EVENT_MODULE_NAME = "灾害事件"
EVENT_LABEL_FIELD = "灾害名称"


@dataclass(frozen=True)
class ModuleRef:
    key: str
    name: str
    label_field: str


# 影响链原有的模块顺序与展示名、标识字段，保持一字不差。
# 新增模块只追加在末尾，避免重构后影响链顺序发生变化。
MODULE_REFS: tuple[ModuleRef, ...] = (
    ModuleRef("team_deploy", "队伍调度", "队伍名称"),
    ModuleRef("material_alloc", "物资调配", "物资名称"),
    ModuleRef("search_rescue", "搜救跟踪", "搜救区域"),
    ModuleRef("first_aid", "医疗救治", "伤者姓名"),
    ModuleRef("comm_tower", "通信保障", "站点位置"),
    ModuleRef("affiliate", "灾民安置", "安置点名称"),
    ModuleRef("damage", "损失评估", "评估区域"),
    ModuleRef("restore", "恢复重建", "重建区域"),
    ModuleRef("volunteer", "志愿者调配", "姓名"),
    ModuleRef("warning", "预警发布", "预警类型"),
    ModuleRef("patrol", "区域巡逻", "巡逻区域"),
    ModuleRef("donation", "社会捐赠", "捐赠方"),
    ModuleRef("shelter", "避难场所", "场所名称"),
    ModuleRef("transport", "交通调度", "车辆编号"),
    ModuleRef("aftermath", "善后工作", "涉及家庭"),
    ModuleRef("training", "演练管理", "演练主题"),
    ModuleRef("tech_support", "技术支撑", "技术类型"),
    ModuleRef("liaison", "对外联络", "联络对象"),
)

MODULE_BY_KEY: dict[str, ModuleRef] = {ref.key: ref for ref in MODULE_REFS}

# 引用字段 → 被引用模块。与 store._count_cross_refs 原有清单保持一致。
REFERENCE_TARGETS: dict[str, str] = {
    "disaster_event_id": EVENT_MODULE,
    "team_deploy_id": "team_deploy",
    "damage_id": "damage",
    "warning_id": "warning",
    "supply_station_id": "supply_station",
}

Tables = Mapping[str, Sequence[Mapping[str, Any]]]


def module_name(module_key: str) -> str:
    if module_key == EVENT_MODULE:
        return EVENT_MODULE_NAME
    ref = MODULE_BY_KEY.get(module_key)
    return ref.name if ref else module_key


def module_label_field(module_key: str) -> str:
    if module_key == EVENT_MODULE:
        return EVENT_LABEL_FIELD
    ref = MODULE_BY_KEY.get(module_key)
    return ref.label_field if ref else "id"


def _table(tables: Tables, module_key: str) -> Sequence[Mapping[str, Any]]:
    return tables.get(module_key, ())


def find_row(tables: Tables, module_key: str, record_id: Any) -> Mapping[str, Any] | None:
    for row in _table(tables, module_key):
        if int(row.get("id", 0)) == int(record_id):
            return row
    return None


def label_of(tables: Tables, module_key: str, row: Mapping[str, Any] | None) -> Any:
    if row is None:
        return None
    return row.get(module_label_field(module_key))


def basis(
    *,
    source_module: str,
    source_id: Any,
    field: str,
    target_module: str,
    target_id: Any,
    target_row: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """生成一份可回查的关联依据；目标缺失时仍保留原位置。"""
    return {
        "模块键": source_module,
        "模块": module_name(source_module),
        "记录编号": int(source_id),
        "引用字段": field,
        "引用模块键": target_module,
        "目标模块": module_name(target_module),
        "引用编号": int(target_id) if target_id is not None else None,
        "目标存在": target_row is not None,
    }


def _entry(tables: Tables, module_ref: ModuleRef, row: Mapping[str, Any],
           field: str, target_module: str, target_id: Any,
           target_row: Mapping[str, Any] | None) -> dict[str, Any]:
    """影响链/关联列表中的一条明细，字段与重构前保持一致并附上关联依据。"""
    record_id = int(row.get("id", 0))
    return {
        "id": record_id,
        "模块": module_ref.name,
        "模块键": module_ref.key,
        "标识": row.get(module_ref.label_field),
        "状态": row.get("status"),
        "待处理": row.get("pending"),
        "异常": row.get("abnormal"),
        # 原记录位置：两次读取版本不同也能凭编号回到这条记录。
        "原记录": {
            "模块键": module_ref.key,
            "记录编号": record_id,
            "标识": row.get(module_ref.label_field),
        },
        "关联依据": basis(
            source_module=module_ref.key,
            source_id=record_id,
            field=field,
            target_module=target_module,
            target_id=target_id,
            target_row=target_row,
        ),
    }


def event_impact(event_id: int, tables: Tables) -> dict[str, Any]:
    """灾害事件影响链：顺序、对象编号、计数口径与重构前完全一致。

    - 只统计 ``disaster_event_id == event_id`` 的关联记录；
    - 只返回有关联记录的模块，模块顺序取 ``MODULE_REFS``；
    - ``count`` 是该模块的关联记录条数，``总关联记录数`` 为求和。
    """
    event = find_row(tables, EVENT_MODULE, event_id)
    if event is None:
        return {"error": "灾害事件不存在"}

    result: dict[str, Any] = {
        "灾害事件": event.get(EVENT_LABEL_FIELD),
        "事件状态": event.get("status"),
        "发生地点": event.get("发生地点"),
        "影响范围": event.get("影响范围"),
        "关联模块": [],
    }

    for module_ref in MODULE_REFS:
        related = [
            _entry(tables, module_ref, row, "disaster_event_id",
                   EVENT_MODULE, event_id, event)
            for row in _table(tables, module_ref.key)
            if row.get("disaster_event_id") == event_id
        ]
        if related:
            result["关联模块"].append({
                "module": module_ref.name,
                "module_key": module_ref.key,
                "count": len(related),
                "entries": related,
            })

    result["总关联记录数"] = sum(m["count"] for m in result["关联模块"])
    return result


def record_associations(module_key: str, record_id: int, tables: Tables) -> dict[str, Any]:
    """按记录找关联：上下行都返回，并给每条关联一份依据明细。

    - 上行：这条记录自己引用了谁（例如搜救记录 → 灾害事件、队伍调度）；
    - 下行：谁引用了这条记录（例如某条搜救记录被哪些模块引用）；
    - 无关模块不返回，无引用的手工记录也能独立查询（两个方向都为空）。
    """
    row = find_row(tables, module_key, record_id)
    if row is None:
        return {"error": "记录不存在"}

    label_field = module_label_field(module_key)
    result: dict[str, Any] = {
        "记录": {
            "模块键": module_key,
            "模块": module_name(module_key),
            "记录编号": int(record_id),
            "标识": row.get(label_field),
            "状态": row.get("status"),
            "待处理": row.get("pending"),
            "异常": row.get("abnormal"),
        },
        "上游关联": [],
        "关联模块": [],
    }

    # 上行：本记录上的引用字段（引用清单按 REFERENCE_TARGETS 固定顺序）。
    for field, target_module in REFERENCE_TARGETS.items():
        if field not in row or row.get(field) is None:
            continue
        target_row = find_row(tables, target_module, row[field])
        result["上游关联"].append({
            "模块": module_name(target_module),
            "模块键": target_module,
            "id": int(row[field]),
            "标识": label_of(tables, target_module, target_row),
            "状态": target_row.get("status") if target_row else None,
            "目标存在": target_row is not None,
            "原记录": {
                "模块键": module_key,
                "记录编号": int(record_id),
                "标识": row.get(label_field),
            },
            "关联依据": basis(
                source_module=module_key,
                source_id=record_id,
                field=field,
                target_module=target_module,
                target_id=row[field],
                target_row=target_row,
            ),
        })

    # 下行：遍历业务模块，找出引用当前记录的记录。
    # 复用 REFERENCE_TARGETS，与影响链的引用口径共用一份清单。
    for module_ref in MODULE_REFS:
        fields = [field for field, target in REFERENCE_TARGETS.items()
                  if target == module_key]
        related: list[dict[str, Any]] = []
        for row_candidate in _table(tables, module_ref.key):
            for field in fields:
                if row_candidate.get(field) != record_id:
                    continue
                related.append(_entry(
                    tables, module_ref, row_candidate, field,
                    module_key, record_id, row))
                break
        if related:
            result["关联模块"].append({
                "module": module_ref.name,
                "module_key": module_ref.key,
                "count": len(related),
                "entries": related,
            })

    result["总关联记录数"] = sum(m["count"] for m in result["关联模块"])
    return result


def count_references(tables: Tables) -> int:
    """统计跨模块引用字段总数（概览卡片口径保持不变）。"""
    count = 0
    for module_key in tables:
        for row in _table(tables, module_key):
            for field in REFERENCE_TARGETS:
                if field in row and row.get(field) is not None:
                    count += 1
    return count


def validate_basis(
    record_basis: Mapping[str, Any],
    tables: Tables,
    *,
    expected_module: str | None = None,
    expected_source_id: int | None = None,
    expected_target_module: str | None = None,
    expected_target_id: int | None = None,
) -> dict[str, Any]:
    """核对一份关联依据当前是否仍然成立。

    无效引用不丢弃依据，也不是按名称重新找一条：``原位置`` 始终保留来源
    模块与记录编号，方便值班员回查。
    """
    source_module = str(record_basis.get("模块键") or "")
    target_module = str(record_basis.get("引用模块键") or "")
    field = record_basis.get("引用字段")
    try:
        source_id = int(record_basis.get("记录编号"))
        target_id = int(record_basis.get("引用编号"))
    except (TypeError, ValueError):
        source_id = target_id = 0

    result: dict[str, Any] = {
        "有效": False,
        "原因": "",
        "依据": dict(record_basis),
        "原位置": {
            "模块键": source_module,
            "模块": module_name(source_module),
            "记录编号": source_id,
        },
        "引用位置": {
            "模块键": target_module,
            "模块": module_name(target_module),
            "记录编号": target_id,
        },
        "当前记录": None,
        "被引用记录": None,
    }

    if expected_module and source_module != expected_module:
        result["原因"] = f"关联依据不属于{module_name(expected_module)}"
        return result
    if expected_source_id is not None and source_id != expected_source_id:
        result["原因"] = f"关联依据指向的原记录不是{expected_source_id}"
        return result
    if expected_target_module and target_module != expected_target_module:
        result["原因"] = f"关联依据没有指向{module_name(expected_target_module)}"
        return result
    if expected_target_id is not None and target_id != expected_target_id:
        result["原因"] = f"关联依据指向的编号不是{expected_target_id}"
        return result
    if field not in REFERENCE_TARGETS or REFERENCE_TARGETS[field] != target_module:
        result["原因"] = "关联依据的引用字段无效"
        return result

    source_row = find_row(tables, source_module, source_id)
    target_row = find_row(tables, target_module, target_id)
    result["当前记录"] = dict(source_row) if source_row else None
    result["被引用记录"] = dict(target_row) if target_row else None

    if source_row is None:
        result["原因"] = f"原记录 {source_module}/{source_id} 已不存在"
        return result
    if target_row is None:
        result["原因"] = f"被引用记录 {target_module}/{target_id} 已不存在"
        return result
    if source_row.get(field) != target_id:
        result["原因"] = "当前记录已不再引用该对象"
        return result

    result["有效"] = True
    result["原因"] = "关联依据仍然有效"
    return result
