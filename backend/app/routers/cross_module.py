"""跨模块协同路由：查询灾害事件影响链、物资储量检查等跨模块功能。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services import service_for
from app.services.orchestrator import (
    check_material_stock,
    get_event_impact,
)
from app.store import store

router = APIRouter(prefix="/api/cross-module", tags=["跨模块协同"])


@router.get("/event-impact/{event_id}")
def read_event_impact(event_id: int) -> dict:
    """查询灾害事件对所有关联模块的影响。

    返回该灾害事件在队伍调度、物资调配、搜救跟踪、
    损失评估、恢复重建、避难场所等所有模块中的关联记录。
    每条记录都附带可回查的关联依据与原记录位置。
    """
    result = get_event_impact(event_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/record-associations/{module}/{entry_id}")
def read_record_associations(module: str, entry_id: int) -> dict:
    """按记录找关联：返回该记录引用的对象和被引用的记录。

    无引用的手工记录同样可以查询，两个方向都为空，不影响记录本身使用。
    """
    if service_for(module) is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    result = store.record_associations(module, entry_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.post("/record-associations/{module}/{entry_id}/basis-check")
def check_record_basis(module: str, entry_id: int, payload: dict[str, Any]) -> dict:
    """核对一份关联依据是否仍然指向当前记录。

    无效引用不会丢弃：响应里始终带 ``原位置``（来源模块 + 记录编号），
    值班员可以据此回查。
    """
    if service_for(module) is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    result = store.validate_basis(
        payload.get("basis") or {},
        expected_module=module,
        expected_source_id=entry_id,
    )
    return result


@router.get("/stock-check")
def read_stock_check(
    material_name: str = Query(..., description="物资名称"),
    quantity: int = Query(..., ge=0, description="需求数量"),
) -> dict:
    """检查物资储备站储量是否满足调配需求。

    物资调配消费物资储备数据：汇总所有已启用储备站中
    匹配物资的储量总量，判断是否满足调配需求。
    """
    return check_material_stock(material_name, quantity)