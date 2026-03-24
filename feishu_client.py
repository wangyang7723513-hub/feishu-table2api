"""
飞书多维表格 API 异步客户端
功能：Token 自动缓存刷新、分页自动拼接、并发控制
"""

import time
import asyncio
import logging
from datetime import date
from typing import Optional, List

import httpx

from date_utils import date_to_timestamp_ms

logger = logging.getLogger(__name__)

# 飞书开放平台 API 基础地址
BASE_URL = "https://open.feishu.cn/open-apis"


class FeishuClient:
    """飞书 API 异步客户端"""

    def __init__(self, app_id: str, app_secret: str, max_concurrent: int = 10):
        """
        初始化客户端

        参数:
            app_id: 飞书应用 App ID
            app_secret: 飞书应用 App Secret
            max_concurrent: 最大并发请求数（防止触发飞书限流）
        """
        self.app_id = app_id
        self.app_secret = app_secret
        self._token: Optional[str] = None
        self._token_expire: float = 0
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10)
        )

    async def close(self):
        """关闭 HTTP 客户端连接"""
        await self._client.aclose()

    async def _get_tenant_access_token(self) -> str:
        """
        获取 tenant_access_token（内部应用）
        自动缓存，提前5分钟刷新
        """
        async with self._lock:
            now = time.time()
            if self._token and now < self._token_expire - 300:
                return self._token

            url = f"{BASE_URL}/auth/v3/tenant_access_token/internal"
            payload = {
                "app_id": self.app_id,
                "app_secret": self.app_secret
            }

            logger.info("正在获取 tenant_access_token...")
            resp = await self._client.post(url, json=payload)
            data = resp.json()

            if data.get("code") != 0:
                error_msg = f"获取 token 失败: {data.get('msg', '未知错误')}"
                logger.error(error_msg)
                raise Exception(error_msg)

            self._token = data["tenant_access_token"]
            self._token_expire = now + data.get("expire", 7200)
            logger.info("tenant_access_token 获取成功，有效期 %d 秒", data.get("expire", 7200))
            return self._token

    async def _get_headers(self) -> dict:
        """构建请求头（含 Authorization）"""
        token = await self._get_tenant_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }

    async def get_table_fields(self, app_token: str, table_id: str, view_id: str = "") -> List[dict]:
        """获取多维表格的字段列表（用于保持返回的 JSON 字段顺序及类型推断）"""
        url = f"{BASE_URL}/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
        headers = await self._get_headers()
        params = {"page_size": 100}
        if view_id:
            params["view_id"] = view_id
            
        all_fields = []
        page_token = None
        
        while True:
            if page_token:
                params["page_token"] = page_token
            
            async with self._semaphore:
                resp = await self._client.get(url, headers=headers, params=params)
                
            data = resp.json()
            if data.get("code") != 0:
                logger.warning(f"获取表格字段失败: {data.get('msg')}")
                break
                
            items = data.get("data", {}).get("items", [])
            for item in items:
                all_fields.append({
                    "name": item.get("field_name"),
                    "type": item.get("type")
                })
            
            if not data.get("data", {}).get("has_more", False):
                break
            page_token = data.get("data", {}).get("page_token")
            
        return all_fields

    async def search_records(
        self,
        app_token: str,
        table_id: str,
        date_field: str,
        start_ts: int,
        end_ts: int,
        page_size: int = 500
    ) -> List[dict]:
        """
        搜索多维表格记录（按日期范围筛选）
        自动处理分页，返回所有匹配的记录列表

        参数:
            app_token: 多维表格 App Token
            table_id: 数据表 Table ID
            date_field: 日期字段名
            start_ts: 起始时间戳（毫秒）
            end_ts: 结束时间戳（毫秒）
            page_size: 每页记录数（最大500）
        """
        url = f"{BASE_URL}/bitable/v1/apps/{app_token}/tables/{table_id}/records/search"
        headers = await self._get_headers()

        # 构建日期范围筛选条件
        filter_body = {
            "conjunction": "and",
            "conditions": [
                {
                    "field_name": date_field,
                    "operator": "isGreater",
                    "value": ["ExactDate", str(start_ts - 1)]
                },
                {
                    "field_name": date_field,
                    "operator": "isLess",
                    "value": ["ExactDate", str(end_ts + 1)]
                }
            ]
        }

        all_records = []
        page_token = None
        page_count = 0

        while True:
            # 构建请求体
            body = {
                "filter": filter_body,
                "automatic_fields": True
            }

            # 构建查询参数
            params = {"page_size": page_size}
            if page_token:
                params["page_token"] = page_token

            # 使用信号量控制并发
            async with self._semaphore:
                resp = await self._client.post(
                    url, headers=headers, json=body, params=params
                )

            data = resp.json()

            if data.get("code") != 0:
                error_msg = (
                    f"查询记录失败 [{app_token}/{table_id}]: "
                    f"{data.get('msg', '未知错误')} (code={data.get('code')})"
                )
                logger.error(error_msg)
                raise Exception(error_msg)

            items = data.get("data", {}).get("items", [])
            all_records.extend(items)
            page_count += 1

            has_more = data.get("data", {}).get("has_more", False)
            if not has_more:
                break

            page_token = data.get("data", {}).get("page_token")

        logger.info(
            "查询完成 [%s/%s]: %d 条记录, %d 页",
            app_token[-6:], table_id[-6:], len(all_records), page_count
        )
        return all_records

    async def get_records_by_date(
        self,
        app_token: str,
        table_id: str,
        date_field: str,
        target_date: date
    ) -> List[dict]:
        """获取指定单日的所有记录"""
        start_ts = date_to_timestamp_ms(target_date, end_of_day=False)
        end_ts = date_to_timestamp_ms(target_date, end_of_day=True)
        return await self.search_records(
            app_token, table_id, date_field, start_ts, end_ts
        )

    async def get_records_by_range(
        self,
        app_token: str,
        table_id: str,
        date_field: str,
        start_date: date,
        end_date: date
    ) -> List[dict]:
        """获取日期区间内的所有记录"""
        start_ts = date_to_timestamp_ms(start_date, end_of_day=False)
        end_ts = date_to_timestamp_ms(end_date, end_of_day=True)
        return await self.search_records(
            app_token, table_id, date_field, start_ts, end_ts
        )
