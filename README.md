# 🚀 飞书多维表格 To API (Feishu Bitable API Service)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9+-blue.svg" alt="Python Version">
  <img src="https://img.shields.io/badge/Framework-FastAPI-green.svg" alt="FastAPI">
  <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License">
</p>

### 🌟 简介
本服务基于 **FastAPI** 构建，旨在解决飞书多维表格原始查询接口数据结构复杂、乱序且难以直接用于报表分析的问题。通过本项目，您可以快速将飞书多维表格转化为规范、整洁且带业务逻辑（同比/环比/重排）的标准 RESTful API。

---

### ✨ 核心亮点功能

- 🎯 **视图级字段排序**
  - 无需在代码中定义字段列表，直接填写您在飞书网页版创建好的 `view_id`。
  - 接口返回的 JSON 字段顺序将**物理对齐**您网页端视图的列顺序，所见即所得。

- 🧹 **智能数据清洗 (Smart Cleaning)**
  - 自动剥离飞书 API 的冗余结构（如多选数组、人员 ID 对象、RichText 包装等）。
  - 支持**查找引用 (Lookup)** 和 **公式 (Formula)** 字段的深度拆解，直接返回最终计算值。

- 📅 **日期标准化格式**
  - 全局自动识别日期类型字段。
  - 统一将飞书毫秒戳转换为标准 `YYYY/MM/DD` 格式（支持北京时间 CST）。

- 📊 **预设业务分析维度**
  - **DOD (昨日 vs 前日)** / **WOW (昨日 vs 7天前)**
  - **YOY (对比去年同星期几)** / **MOM (本月累计对比)** / **YTD (年累计对比)**
  - 支持通过参数 `?date=YYYY-MM-DD` 任意切换基准日期，不仅限于昨日。

---

### 📦 快速开始

#### 1. 环境准备
```bash
# 获取源码后安装依赖
pip install -r requirements.txt
```

#### 2. 配置文件 (`config.ini`)
```ini
[feishu]
app_id = cli_123...          ; 飞书应用凭证
app_secret = xxxxxxxxx...     ; 飞书应用密钥

[server]
host = 0.0.0.0               ; 启动地址
port = 8000                  ; 启动端口

[table:plaza]
name = 广场数据统计
app_token = L99TbRD...       ; 表格 App Token
table_id = tblKSN9a...       ; 数据表 Table ID
date_field = 统计日期         ; 指定用于过滤的时间列名称
view_id = vew6MVc9l9        ; 建议配置，用于激活字段顺序排列功能
```

#### 3. 运行项目
```bash
python app.py
```
启动后访问 `http://localhost:8000/docs` 即可通过交互式文档直接测试接口。

---

### 🛠️ API 体系结构

| 分类 | 接口路径 | 计算逻辑说明 |
| :--- | :--- | :--- |
| **基础** | `/api/tables/{key}/yesterday` | 获取单一基准日的全量记录 |
| **同比** | `/api/tables/{key}/yoy` | 主日期 vs 去年同期（自动对齐星期属性） |
| **累进** | `/api/tables/{key}/mom` | 1号至主日期全量累加数据对比 |
| **区间** | `/api/tables/{key}/range` | `?start=XXX&end=XXX` 自定义时间跨度提取 |

---

### 🔐 飞书应用权限配置须知

为了程序稳定运行，请确保您的飞书应用已开启以下权限：
1. **多维表格**：
   - `bitable:app:readonly`（读取多维表格数据）
   - `bitable:view:readonly`（获取表格视图及字段配置）
2. **应用接入**：
   - 如果表格是私有的，请将该“飞书应用”作为**协作者**添加进该多维表格中。

---

### 📄 开源协议
[MIT License](LICENSE)
