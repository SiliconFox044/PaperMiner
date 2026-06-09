# PaperMiner

面向中文法学论文场景的本地 RAG 工具。它的核心目标不是“关键词检索”，而是把你的文献库变成一个能支持论文写作的论点检索与问答系统。

当前版本已经按 Windows 桌面公测版方向完成重构：
- 前端默认走同源 `/api`，开发环境通过 Vite 代理到后端
- 后端支持统一运行时目录，不再依赖仓库内固定 `data/` 与 `Paper_RAG/config/.env`
- 新增首启配置接口，可在桌面版中填写并校验 API Key
- 新增 Electron 壳与 PyInstaller/Electron Builder 打包骨架

## 核心功能

### 1. 文档库
- 上传中文法学 PDF
- 自动完成 PDF 解析、文本清洗、切块、向量化与本地存储
- 支持文件夹分类、拖拽归档、单条/批量删除、失败重试

### 2. 观点搜索
- 输入论文中的一段论点
- 在所选文献范围内召回相关原文片段
- 输出“充分支持 / 部分支持 / 明确反驳 / 缺乏支撑”的分析结论

### 3. 知识问答
- 基于整个文献库进行问答
- 输出结构化回答并附带引用原文
- 支持历史会话与文献范围筛选

## 运行形态

### 开发模式
- 前端：React 18 + Vite
- 后端：FastAPI + Qdrant + LangChain
- 启动方式：前后端分开运行

### 桌面模式
- 壳层：Electron
- 后端：PyInstaller 打包后的 Python sidecar
- 前端：Vite 构建后的静态资源，由 FastAPI 直接托管

## 外部依赖

首版桌面版仍需用户自行提供以下 API Key：
- `DEEPSEEK_API_KEY`
- `ZHIPU_API_KEY`
- `SILICONFLOW_API_KEY`
- `MINERU_API_KEY`

可选观测配置：
- `LANGFUSE_PUBLIC_KEY`
- `LANGFUSE_SECRET_KEY`
- `LANGFUSE_BASE_URL`（自建 Langfuse 时填写；默认 `https://cloud.langfuse.com`）

说明：
- 首版不内置平台账号
- 首版不支持离线模型
- 软件本体可以分发，但核心功能依赖联网
- Langfuse tracing 为可选能力；未配置时应用会自动降级为无 tracing 模式

## 运行时目录

### 开发模式默认
- `APP_MODE=development`
- 数据默认仍落在仓库根目录，便于本地开发调试

### 桌面模式默认
- `%LOCALAPPDATA%/PaperMiner/`

目录结构：

```text
PaperMiner/
├── config/
│   └── .env
├── data/
│   ├── papers/
│   ├── qdrant/
│   ├── history/
│   ├── checkpoints/
│   ├── paper_registry.json
│   └── md5_records.json
└── logs/
```

如果桌面版首次启动时检测到仓库中的旧版 `data/` 或 `Paper_RAG/config/.env`，设置页会提示导入。

## 本地开发

### 环境要求

建议版本：

| 工具 | 版本建议 |
|------|----------|
| Python | 3.13+ |
| Node.js | 20+ |
| pnpm | 10+ |

### 1. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

### 2. 安装前端依赖

```bash
cd frontend
pnpm install
```

### 3. 启动后端

```bash
python dev_runner.py
```

默认监听：
- `http://127.0.0.1:8000`

### 4. 启动前端

```bash
cd frontend
pnpm dev
```

默认监听：
- `http://127.0.0.1:5173`

说明：
- 前端默认请求同源 `/api`
- 开发环境由 `frontend/vite.config.ts` 代理到 `http://127.0.0.1:8000`

## 首启配置

无论是开发环境还是桌面环境，未完成 API Key 配置时都会进入设置页。

设置页支持：
- 查看当前配置状态
- 保存 API Key 到运行时 `config/.env`
- 对 DeepSeek、智谱、SiliconFlow 做在线连通性校验
- 导入旧版仓库中的 `data/` 与 `.env`

## Langfuse Tracing

后端已为以下关键链路接入 Langfuse tracing：
- `/api/retrieve` 的向量检索、rerank、观点分析
- `/api/answer` 的检索、QA 生成、结构化解析
- PDF 处理流水线中的 embedding 批处理与入库前主流程

启用方式：

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_TRACING_ENABLED=true
```

说明：
- 应用会在 Langfuse SDK 存在且密钥已配置时自动启用 tracing
- 代码同时兼容 `LANGFUSE_HOST`，但优先使用 `LANGFUSE_BASE_URL`
- 为降低敏感信息暴露风险，接入层会对常见邮箱、手机号、Bearer token 与 key/value 形式的密钥做基础脱敏

## 打包桌面版

### 1. 构建前端静态资源

```bash
cd frontend
pnpm install
pnpm build
```

### 2. 构建后端 sidecar

```powershell
pwsh ./scripts/build_backend.ps1
```

输出目录：

```text
dist/backend/paperminer-backend/
```

### 3. 构建 Electron 安装器

```bash
cd desktop
npm install
npm run build:installer
```

输出目录：

```text
desktop/dist/
```

当前桌面打包策略：
- Python 后端：`PyInstaller onedir`
- 安装器：`electron-builder + NSIS`

## 维护脚本

```bash
# 清理孤立向量
python scripts/clean_orphan_chunks.py

# 重新索引全部论文
python scripts/reindex_all_papers.py
```

这两个脚本都会自动读取当前运行时目录，不再写死仓库内 `data/`。

## 当前边界

- 暂时仍以中文法学 PDF 为主场景
- 对表格、公式、图片的识别能力有限
- 首版桌面版未做代码签名，Windows 可能出现 SmartScreen 提示
- MinerU 首版仅做保存态校验，真正可用性会在首次 PDF 解析时验证

## 许可证

MIT License
