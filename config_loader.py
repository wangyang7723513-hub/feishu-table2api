"""
配置文件加载模块
从 config.ini 读取飞书凭证、服务器设置和多维表格配置
"""

import configparser
from dataclasses import dataclass, field
from typing import Dict


@dataclass
class TableConfig:
    """单个多维表格配置"""
    key: str           # 标识符（来自 section 名，如 t1）
    name: str          # 显示名称
    app_token: str     # 多维表格 App Token
    table_id: str      # 数据表 Table ID
    date_field: str    # 日期字段名称
    view_id: str = ""  # 视图 ID（用于按视图的字段顺序排序输出，如果不填则为默认顺序）
    field_names: list = field(default_factory=list) # 缓存的字段顺序列表
    field_types: dict = field(default_factory=dict) # 缓存的字段类型字典


@dataclass
class AppConfig:
    """应用全局配置"""
    app_id: str        # 飞书应用 App ID
    app_secret: str    # 飞书应用 App Secret
    host: str          # 服务监听地址
    port: int          # 服务监听端口
    yoy_offset: int    # 同比偏移天数
    tables: Dict[str, TableConfig] = field(default_factory=dict)


def load_config(path: str = "config.ini") -> AppConfig:
    """
    加载配置文件
    自动识别所有 [table:xxx] 段落作为表格配置
    """
    parser = configparser.ConfigParser()
    # 保持 key 的原始大小写
    parser.optionxform = str
    read_files = parser.read(path, encoding="utf-8")

    if not read_files:
        raise FileNotFoundError(f"配置文件未找到: {path}")

    # 读取飞书凭证
    if not parser.has_section("feishu"):
        raise ValueError("配置文件缺少 [feishu] 段落")

    config = AppConfig(
        app_id=parser.get("feishu", "app_id"),
        app_secret=parser.get("feishu", "app_secret"),
        host=parser.get("server", "host", fallback="0.0.0.0"),
        port=parser.getint("server", "port", fallback=8000),
        yoy_offset=parser.getint("default", "yoy_offset", fallback=-364),
    )

    # 自动发现所有 [table:xxx] 段落
    for section in parser.sections():
        if section.startswith("table:"):
            key = section[6:]  # 去掉 "table:" 前缀
            tc = TableConfig(
                key=key,
                name=parser.get(section, "name", fallback=key),
                app_token=parser.get(section, "app_token"),
                table_id=parser.get(section, "table_id"),
                date_field=parser.get(section, "date_field"),
                view_id=parser.get(section, "view_id", fallback="")
            )
            config.tables[key] = tc

    if not config.tables:
        raise ValueError("配置文件中未定义任何表格（需要 [table:xxx] 段落）")

    return config
