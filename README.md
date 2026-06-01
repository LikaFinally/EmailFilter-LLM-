# 个人邮件分类系统

个人邮件分类系统是一个基于 FastAPI 的邮件分类服务。项目将可配置规则、冲突检测、可选 LLM 辅助、分类日志和人工修正整合到一个轻量但完整的邮件分类流程中，适合本地开发、功能验证和二次扩展。

系统默认使用 Mock LLM，保证在没有外部 API 的情况下也能稳定运行；配置 OpenAI-compatible 接口后，可以切换到真实 LLM 辅助分类。

## 功能特性

- 邮件导入、邮件列表查询、单封分类和批量分类
- 分类类别与规则管理，规则存储在 SQLite 数据库中
- 规则引擎支持 `sender`、`subject`、`body`、`attachment` 四类字段
- 规则匹配方式支持 `contains`、`exact`、`regex`、`domain`
- 冲突检测覆盖无规则命中、最高分不足、分差过小和高风险类别冲突
- 支持 Mock / Real 双模式 LLM，真实调用失败时自动回退 Mock
- 最终决策来源包括 `RULE`、`LLM`、`HYBRID`、`MANUAL`
- 分类结果、分类日志和人工修正记录持久化
- 支持导出单封邮件完整分类链路
- 支持只读 IMAP 导入最近邮件
- 提供基于 Jinja2 的轻量 Web 页面
- 提供固定种子数据、评估脚本和自动化测试

## 技术栈

- Python 3.11+
- FastAPI
- SQLAlchemy 2.x
- Pydantic 2.x
- SQLite
- Jinja2
- Uvicorn
- `unittest` / FastAPI TestClient

## 项目结构

```text
.
├── app/
│   ├── api/          # FastAPI 路由
│   ├── core/         # 配置、常量、数据库初始化
│   ├── models/       # SQLAlchemy ORM 模型
│   ├── schemas/      # Pydantic 请求与响应模型
│   ├── services/     # 业务逻辑
│   ├── static/       # Web 页面静态资源
│   ├── templates/    # Jinja2 模板
│   └── ui_router.py  # Web 页面路由
├── scripts/          # 数据库初始化、种子数据、评估等脚本
├── tests/            # 自动化测试
├── main.py           # FastAPI 应用入口
├── requirements.txt
└── .env.example
```

## 快速开始

安装依赖：

```bash
pip install -r requirements.txt
```

初始化数据库并导入固定种子数据：

```bash
python scripts/reseed_demo_data.py
```

启动服务：

```bash
uvicorn main:app --reload
```

常用访问入口：

```text
http://127.0.0.1:8000/
http://127.0.0.1:8000/docs
http://127.0.0.1:8000/ui
http://127.0.0.1:8000/ui/emails
```

## 环境变量配置

应用会读取系统环境变量，也会在启动时加载项目根目录的 `.env` 文件。可以参考 `.env.example` 创建本地 `.env`。

### LLM 配置

真实 LLM 模式需要配置以下变量：

```env
LLM_ENABLED=true
LLM_BASE_URL=https://your-provider.example.com/v1
LLM_API_KEY=your-api-key
LLM_MODEL=your-model-name
LLM_TIMEOUT=30
```

只有在 `LLM_ENABLED=true` 且 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 都存在时，系统才会尝试真实 LLM 调用。如果配置缺失、网络失败或响应解析失败，系统会自动回退到 Mock 模式。

### IMAP 配置

只读 IMAP 导入需要配置：

```env
EMAIL_ADDRESS=your-account@example.com
IMAP_HOST=imap.example.com
IMAP_PORT=993
IMAP_USER=your-account@example.com
IMAP_PASSWORD=your-password-or-app-password
IMAP_MAILBOX=INBOX
IMAP_USE_SSL=true
```

IMAP 流程只读取最近邮件并写入本地 `emails` 表，不会删除、移动或标记邮箱中的原始邮件。

## API 概览

### 邮件接口

- `POST /api/emails/import`：批量导入邮件
- `POST /api/emails/import/imap`：只读 IMAP 导入最近邮件
- `GET /api/emails`：查询邮件列表
- `GET /api/emails/{id}`：查询单封邮件
- `POST /api/emails/{id}/classify`：单封邮件分类
- `POST /api/emails/classify/batch`：批量分类
- `GET /api/emails/{id}/trace`：导出单封邮件完整分类链路

### 分类结果接口

- `GET /api/classifications`：查询分类结果列表
- `GET /api/classifications/{id}`：查询分类结果详情
- `POST /api/classifications/{id}/correct`：人工修正分类结果

### 分类与规则接口

- `GET /api/categories`：查询分类列表
- `POST /api/categories`：创建分类
- `PUT /api/categories/{id}`：更新分类
- `GET /api/rules`：查询规则列表
- `POST /api/rules`：创建规则
- `PUT /api/rules/{id}`：更新规则
- `DELETE /api/rules/{id}`：删除规则
- `PATCH /api/rules/{id}/toggle`：启用或停用规则
- `POST /api/rules/draft`：根据自然语言描述生成规则草稿

### 日志接口

- `GET /api/logs/email/{email_id}`：按邮件查询分类日志

## 分类流程

1. 读取待分类邮件。
2. 加载数据库中启用的分类和规则。
3. 规则引擎对邮件字段执行匹配，并累计分类得分。
4. 冲突检测器判断规则结果是否稳定。
5. 当规则结果不稳定时，调用 LLM 服务进行辅助判断。
6. 分类服务融合规则与 LLM 结果，生成最终分类。
7. 保存分类结果并更新邮件处理状态。
8. 写入规则命中、冲突检测、LLM 决策、最终决策和人工修正日志。

## 种子数据与评估

重置本地固定数据集：

```bash
python scripts/reseed_demo_data.py
```

重新分类并输出评估结果：

```bash
python scripts/evaluate_classification.py --reclassify-all
```

评估脚本会输出总邮件数、参与评估邮件数、决策来源分布、分类结果分布、待人工审核比例、准确率、各类别 precision / recall / F1 和混淆摘要。

## 测试

运行测试套件：

```bash
python -m unittest discover -s tests -p "test_*.py"
```

当前测试覆盖规则匹配、冲突检测、分类主流程、LLM 回退、IMAP 导入、规则草稿生成和 UI 路由等关键路径。

## 本地文件与提交说明

仓库不会提交以下本地运行或私有文件：

- `.env`
- `data/` 下的 SQLite 数据库和导出结果
- Python 缓存和测试缓存
- 编辑器配置
- 私人笔记、生成型材料和本地导出脚本

请使用 `.env.example` 了解配置格式，真实密钥只应保存在本地 `.env` 或部署环境变量中。
