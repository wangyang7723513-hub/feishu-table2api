"""
飞书多维表格 API 服务
基于 FastAPI 构建，提供多维表格数据查询接口

API 路由:
  GET /api/tables                        - 列出所有已配置的表格
  GET /api/tables/{table_key}/yesterday        - 昨日数据
  GET /api/tables/{table_key}/dod              - 日环比（昨日 vs 前日）
  GET /api/tables/{table_key}/wow              - 周环比（昨日 vs 7天前）
  GET /api/tables/{table_key}/yoy              - 同比（昨日 vs 去年同星期几）
  GET /api/tables/{table_key}/mom              - 月同比（本月至昨日 vs 去年同期）
  GET /api/tables/{table_key}/ytd              - 年累计同比（本年至昨日 vs 去年同期）
  GET /api/tables/{table_key}/range            - 自定义日期区间查询
"""

import asyncio
import logging
from datetime import date as date_obj, datetime, timezone, timedelta
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from config_loader import load_config, AppConfig, TableConfig
from feishu_client import FeishuClient
from date_utils import (
    get_yesterday, get_dod_date, get_wow_date, get_yoy_date,
    get_mom_periods, get_ytd_periods
)

# 日志配置
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

# 全局变量
config: AppConfig = None
feishu: FeishuClient = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理：启动时加载配置，关闭时释放连接"""
    global config, feishu
    logger.info("正在加载配置...")
    config = load_config()
    logger.info("已加载 %d 个表格配置", len(config.tables))

    feishu = FeishuClient(config.app_id, config.app_secret)
    logger.info("飞书客户端初始化完成")

    for key, tc_item in config.tables.items():
        try:
            fields_info = await feishu.get_table_fields(tc_item.app_token, tc_item.table_id, tc_item.view_id)
            if fields_info:
                tc_item.field_names = [f["name"] for f in fields_info]
                tc_item.field_types = {f["name"]: f["type"] for f in fields_info}
                logger.info(f"成功拉取表格 {key} 的字段列表，共 {len(fields_info)} 个字段")
        except Exception as e:
            logger.warning(f"拉取表格 {key} 字段列表失败: {e}")

    yield

    await feishu.close()
    logger.info("服务已关闭")


app = FastAPI(
    title="飞书多维表格 API",
    description="基于飞书多维表格的数据查询与对比分析接口",
    version="1.0.0",
    lifespan=lifespan
)

# CORS 跨域支持（允许前端访问）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================== 工具函数 ====================

def get_table_config(table_key: str) -> TableConfig:
    """根据标识符获取表格配置，不存在则抛出404"""
    if table_key not in config.tables:
        raise HTTPException(
            status_code=404,
            detail=f"表格 '{table_key}' 未在配置文件中定义"
        )
    return config.tables[table_key]


def make_response(data: dict, table_key: str, table_name: str, query_type: str):
    """统一响应格式"""
    return {
        "code": 0,
        "message": "成功",
        "table_key": table_key,
        "table_name": table_name,
        "query_type": query_type,
        "data": data
    }


def make_error_response(message: str, code: int = -1):
    """统一错误响应格式"""
    return {"code": code, "message": message, "data": None}


# 北京时间时区
CST = timezone(timedelta(hours=8))

def format_date_ms(ms_val):
    """将毫秒时间戳格式化为 YYYY/MM/DD"""
    if ms_val and isinstance(ms_val, (int, float)):
        try:
            return datetime.fromtimestamp(ms_val / 1000, tz=CST).strftime('%Y/%m/%d')
        except Exception:
            return ms_val
    return ms_val

def simplify_field_value(val, field_name=None, tc: TableConfig = None):
    """
    简化飞书多维表格 API 返回的复杂字段格式，抽取最终的值
    将嵌套的列表或字典还原为直接的值，并对日期进行自动格式化
    """
    if val is None:
        return None
        
    # 处理公式、查找引用类型 {"type": 2, "value": [...] } 等
    if isinstance(val, dict):
        if "value" in val and isinstance(val["value"], list):
            if len(val["value"]) > 0:
                inner = val["value"][0]
                # 如果容器层标记了是日期相关的类型（5:日期, 1001:查找引用日期, 1011:查找引用公式日期等）
                if val.get("type") in (5, 1001, 1011):
                    return format_date_ms(inner)
                return simplify_field_value(inner, field_name, tc)
            return None
        # 人员类型字典处理
        if "name" in val:
            return val.get("name")
        if "text" in val:
            return val.get("text")
        return str(val)

    # 处理列表集合类型
    if isinstance(val, list):
        if len(val) == 0:
            return None
            
        first = val[0]
        # 针对包含文本节点的段落/文本字段：[{"type": "text", "text": "内容"}, ...]
        if isinstance(first, dict):
            # 收集每个字典元素的重要文本进行拼接，对于单项则直接展开，对于多项文本字段用拼接
            texts = []
            for item in val:
                if isinstance(item, dict):
                    if "text" in item:
                        texts.append(str(item.get("text")))
                    elif "name" in item:
                        texts.append(str(item.get("name")))
                    elif "value" in item and isinstance(item["value"], list) and len(item["value"]) > 0:
                        inner = item["value"][0]
                        # 检查内层是否是日期
                        if item.get("type") in (5, 1001, 1011):
                            texts.append(format_date_ms(inner))
                        else:
                            texts.append(str(simplify_field_value(inner, field_name, tc)))
            
            # 判断是否是普通文本片段拼接
            is_rich_text = any(isinstance(i, dict) and i.get("type") == "text" for i in val)
            join_str = "" if is_rich_text else ", "
            return join_str.join(texts) if texts else str(val)

        # 针对纯选项类型字符串数组，如多选字段 ["A", "B"]
        if isinstance(first, str):
            return ", ".join(val)

    # 利用外部的字段类型表再次判断是否是原生数值型日期戳
    if tc and field_name and tc.field_types:
        f_type = tc.field_types.get(field_name)
        # 5: 日期类型
        if f_type == 5 and isinstance(val, (int, float)):
            return format_date_ms(val)

    # 已经是基本类型
    return val

def format_period_data(records: list, start_date: date_obj, end_date: date_obj, tc: TableConfig = None) -> dict:
    """格式化带日期区间的数据，并按表格视图字段顺序重排 JSON，同时简化复杂的值结构"""
    if records:
        for r in records:
            if "fields" in r:
                # 步骤一：简化所有的值并进行格式化
                cleaned_fields = {k: simplify_field_value(v, k, tc) for k, v in r["fields"].items()}
                
                # 步骤二：按照 tc.field_names 进行重排（如果存在）
                if tc and tc.field_names:
                    ordered_fields = {}
                    for f_name in tc.field_names:
                        if f_name in cleaned_fields:
                            ordered_fields[f_name] = cleaned_fields[f_name]
                    for f_name, f_val in cleaned_fields.items():
                        if f_name not in ordered_fields:
                            ordered_fields[f_name] = f_val
                    r["fields"] = ordered_fields
                else:
                    r["fields"] = cleaned_fields

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "records": records,
        "total": len(records)
    }


# ==================== API 路由 ====================

@app.get("/api/health")
async def health_check():
    """健康检查"""
    return {"status": "ok", "tables_count": len(config.tables)}


@app.get("/api/tables")
async def list_tables():
    """列出所有已配置的表格及其可用接口"""
    tables = []
    for key, tc in config.tables.items():
        tables.append({
            "key": key,
            "name": tc.name,
            "date_field": tc.date_field,
            "endpoints": {
                "yesterday": f"/api/tables/{key}/yesterday",
                "dod": f"/api/tables/{key}/dod",
                "wow": f"/api/tables/{key}/wow",
                "yoy": f"/api/tables/{key}/yoy",
                "mom": f"/api/tables/{key}/mom",
                "ytd": f"/api/tables/{key}/ytd",
                "range": f"/api/tables/{key}/range?start=YYYY-MM-DD&end=YYYY-MM-DD",
            }
        })
    return {"code": 0, "message": "成功", "data": tables}


@app.get("/api/tables/{table_key}/yesterday")
async def get_yesterday_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    获取单日数据
    默认返回昨日全部记录，也可通过 date 参数指定任意日期
    """
    tc = get_table_config(table_key)
    
    try:
        if date:
            target = date_obj.fromisoformat(date)
        else:
            target = get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")

    try:
        records = await feishu.get_records_by_date(
            tc.app_token, tc.table_id, tc.date_field, target
        )
        return make_response(
            format_period_data(records, target, target, tc),
            table_key, tc.name, "yesterday"
        )
    except Exception as e:
        logger.error("查询昨日数据失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/dod")
async def get_dod_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    日环比（Day over Day）
    同时返回基准日和前日的数据，用于日环比分析
    """
    tc = get_table_config(table_key)
    try:
        target = date_obj.fromisoformat(date) if date else get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")
        
    compare_date = get_dod_date(target)

    try:
        current_records, compare_records = await asyncio.gather(
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, target
            ),
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, compare_date
            )
        )
        return make_response({
            "current": format_period_data(current_records, target, target, tc),
            "comparison": format_period_data(compare_records, compare_date, compare_date, tc)
        }, table_key, tc.name, "dod")
    except Exception as e:
        logger.error("日环比查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/wow")
async def get_wow_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    周环比（Week over Week）
    同时返回基准日和7天前的数据，用于周环比分析
    """
    tc = get_table_config(table_key)
    try:
        target = date_obj.fromisoformat(date) if date else get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")
        
    compare_date = get_wow_date(target)

    try:
        current_records, compare_records = await asyncio.gather(
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, target
            ),
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, compare_date
            )
        )
        return make_response({
            "current": format_period_data(current_records, target, target, tc),
            "comparison": format_period_data(compare_records, compare_date, compare_date, tc)
        }, table_key, tc.name, "wow")
    except Exception as e:
        logger.error("周环比查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/yoy")
async def get_yoy_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    同比（Year over Year - 同星期几）
    基准日 vs 去年同星期几（基于 config.ini 的 yoy_offset 偏移量）
    例：yoy_offset=-364，2026-03-23(周一) vs 2025-03-24(周一)
    """
    tc = get_table_config(table_key)
    try:
        target = date_obj.fromisoformat(date) if date else get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")
        
    compare_date = get_yoy_date(target, config.yoy_offset)

    try:
        current_records, compare_records = await asyncio.gather(
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, target
            ),
            feishu.get_records_by_date(
                tc.app_token, tc.table_id, tc.date_field, compare_date
            )
        )
        return make_response({
            "current": format_period_data(current_records, target, target, tc),
            "comparison": format_period_data(compare_records, compare_date, compare_date, tc),
            "offset_days": config.yoy_offset
        }, table_key, tc.name, "yoy")
    except Exception as e:
        logger.error("同比查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/mom")
async def get_mom_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    月同比（Month over Month - 同比去年同月）
    当期：本月1日 ~ 基准日
    同比：去年同月1日 ~ 保持天数一致（不足则取整月）
    例：2026-03-01~03-23 vs 2025-03-01~03-23
    """
    tc = get_table_config(table_key)
    try:
        target = date_obj.fromisoformat(date) if date else get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")
        
    periods = get_mom_periods(target)

    try:
        current_records, compare_records = await asyncio.gather(
            feishu.get_records_by_range(
                tc.app_token, tc.table_id, tc.date_field,
                periods["current"]["start"], periods["current"]["end"]
            ),
            feishu.get_records_by_range(
                tc.app_token, tc.table_id, tc.date_field,
                periods["comparison"]["start"], periods["comparison"]["end"]
            )
        )
        return make_response({
            "current": format_period_data(
                current_records,
                periods["current"]["start"], periods["current"]["end"], tc
            ),
            "comparison": format_period_data(
                compare_records,
                periods["comparison"]["start"], periods["comparison"]["end"], tc
            )
        }, table_key, tc.name, "mom")
    except Exception as e:
        logger.error("月同比查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/ytd")
async def get_ytd_data(
    table_key: str,
    date: str = Query(None, description="目标日期，格式 YYYY-MM-DD。不传则默认取昨日")
):
    """
    年累计同比（Year to Date）
    当期：本年1月1日 ~ 基准日
    同比：去年1月1日 ~ 去年的基准对应日期
    例：2026-01-01~03-23 vs 2025-01-01~03-23
    """
    tc = get_table_config(table_key)
    try:
        target = date_obj.fromisoformat(date) if date else get_yesterday()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD 格式")
        
    periods = get_ytd_periods(target)

    try:
        current_records, compare_records = await asyncio.gather(
            feishu.get_records_by_range(
                tc.app_token, tc.table_id, tc.date_field,
                periods["current"]["start"], periods["current"]["end"]
            ),
            feishu.get_records_by_range(
                tc.app_token, tc.table_id, tc.date_field,
                periods["comparison"]["start"], periods["comparison"]["end"]
            )
        )
        return make_response({
            "current": format_period_data(
                current_records,
                periods["current"]["start"], periods["current"]["end"], tc
            ),
            "comparison": format_period_data(
                compare_records,
                periods["comparison"]["start"], periods["comparison"]["end"], tc
            )
        }, table_key, tc.name, "ytd")
    except Exception as e:
        logger.error("年同比查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tables/{table_key}/range")
async def get_range_data(
    table_key: str,
    start: str = Query(..., description="起始日期，格式 YYYY-MM-DD"),
    end: str = Query(..., description="结束日期，格式 YYYY-MM-DD")
):
    """
    自定义日期区间查询
    通过 start 和 end 参数指定日期范围
    例: /api/tables/t1/range?start=2026-03-01&end=2026-03-23
    """
    tc = get_table_config(table_key)

    try:
        start_date = date_obj.fromisoformat(start)
        end_date = date_obj.fromisoformat(end)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="日期格式错误，请使用 YYYY-MM-DD 格式"
        )

    if start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="起始日期不能晚于结束日期"
        )

    try:
        records = await feishu.get_records_by_range(
            tc.app_token, tc.table_id, tc.date_field,
            start_date, end_date
        )
        return make_response(
            format_period_data(records, start_date, end_date, tc),
            table_key, tc.name, "range"
        )
    except Exception as e:
        logger.error("区间查询失败 [%s]: %s", table_key, str(e))
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 启动入口 ====================

if __name__ == "__main__":
    import uvicorn
    cfg = load_config()
    uvicorn.run(
        "app:app",
        host=cfg.host,
        port=cfg.port,
        reload=True,
        log_level="info"
    )
