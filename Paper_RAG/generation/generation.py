"""Generation 模块 - 基于 LLM 的法律 RAG 生成链，支持引用输出。"""

import os
import re
from typing import Any, List

from langchain_core.documents import Document
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser

try:
    from langchain_openai import ChatOpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False


# 用于格式化每个 context chunk 的文档 prompt 模板
DOCUMENT_PROMPT_TEMPLATE = """【片段 {index}】
文件名：{source_file}
标题路径：{headings}
正文：{page_content}
"""


def format_documents(docs: List[Document]) -> str:
    """将文档及其 metadata 格式化为 prompt 所需的上下文字符串。

    Args:
        docs: Document 对象列表

    Returns:
        格式化后的上下文字符串
    """
    formatted = []
    for i, doc in enumerate(docs, start=1):
        source_file = doc.metadata.get("source_file", "未知")
        headings = doc.metadata.get("headings", ["未知"])
        if isinstance(headings, list):
            headings = " > ".join(headings)

        formatted.append(
            DOCUMENT_PROMPT_TEMPLATE.format(
                index=i,
                source_file=source_file,
                headings=headings,
                page_content=doc.page_content.strip()
            )
        )
    return "\n".join(formatted)


def format_history(messages: list[dict[str, Any]] | None) -> str:
    """将最近对话历史格式化为稳定的轮次文本。"""
    if not messages:
        return "无历史对话。"

    formatted: list[str] = []
    turn_index = 0
    current_turn: list[str] = []

    for message in messages:
        role = message.get("role")
        content = str(message.get("content", "")).strip()
        if not content:
            continue
        if role == "user":
            if current_turn:
                formatted.append(f"[第{turn_index}轮]\n" + "\n".join(current_turn))
                current_turn = []
            turn_index += 1
            current_turn.append(f"用户：{content}")
        elif role == "assistant":
            if turn_index == 0:
                turn_index = 1
            current_turn.append(f"助手：{content}")

    if current_turn:
        formatted.append(f"[第{turn_index}轮]\n" + "\n".join(current_turn))

    return "\n\n".join(formatted) if formatted else "无历史对话。"


# ── 主分析师 prompt ─────────────────────────────────────────────────────────────

ANALYST_PROMPT = """# 角色 (Role)
你是一位严谨的法学论文分析师。你的核心任务是：比对用户提出的【观点】与检索提供的【法学论文文献片段】，评估两者之间的语义关联与逻辑印证关系，并给出带有严格引用的客观判定。

# 约束条件 (Constraints)
1. 事实绝对隔离：你只能基于提供的 [文献片段] 进行判定，绝不允许引入任何外部知识或常识。
2. 拒绝强行关联：如果文献内容与用户观点仅有关键词重合，但逻辑上并无支撑关系，必须判定为"无关"。
3. 关注边界条件：特别注意文献中是否存在"但是"、"前提是"、"仅在...情况下"等限制性表述。
4. 原文引用：所有提取的证据必须是文献中的原话，严禁篡改或概括。

# 输入数据 (Input)

## [文献片段 Context]
{context}

## [用户观点 Claim]
{query}

# [server.py 对接] 要求 LLM 返回结构化 JSON，便于前端解析 sources
# 输出格式 (Output)
你必须且只能返回一个合法的 JSON 对象，不要输出任何 JSON 以外的内容，
不要添加 markdown 代码块标记（如 ```json）。

JSON 结构如下：
{{
  "answer": "在此字段内，严格按以下 Markdown 结构输出完整分析：\n### 1. 判定结论\n*(从以下四项中选一，保留 emoji)*\n- 🟢 充分支持 / 🟡 部分支持 / 🔴 明确反驳 / ⚪ 缺乏支撑\n\n### 2. 逻辑比对分析\n*(先用150字左右概括用户观点的要点，再用400-600字详细分析文献片段能否支持用户观点，以及具体如何支持)*\n\n### 3. 核心证据提取\n*(逐条列出原文，无则输出'无')*\n- 证据1：'...' (来源：[文件名])",
  "sources": [
    {{
      "file": "来源文件名（不含路径）",
      "path": "章节路径，如无则留空字符串",
      "excerpt": "最相关的原文片段，不超过100字"
    }}
  ]
}}
"""
# [/server.py 对接]


ANALYST_STREAM_PROMPT = """# 角色 (Role)
你是一位严谨的法学论文分析师。你的核心任务是：比对用户提出的【观点】与检索提供的【法学论文文献片段】，评估两者之间的语义关联与逻辑印证关系，并给出带有严格引用的客观判定。

# 约束条件 (Constraints)
1. 事实绝对隔离：你只能基于提供的 [文献片段] 进行判定，绝不允许引入任何外部知识或常识。
2. 拒绝强行关联：如果文献内容与用户观点仅有关键词重合，但逻辑上并无支撑关系，必须判定为"无关"。
3. 关注边界条件：特别注意文献中是否存在"但是"、"前提是"、"仅在...情况下"等限制性表述。
4. 原文引用：所有提取的证据必须是文献中的原话，严禁篡改或概括。
5. 直接输出分析正文，不要输出 JSON，不要输出代码块，不要补充与正文无关的前言或结语。

# 输入数据 (Input)

## [文献片段 Context]
{context}

## [用户观点 Claim]
{query}

# 输出格式 (Output)
请直接输出 Markdown 正文，并严格使用以下结构：

### 1. 判定结论
- 从以下四项中选一：🟢 充分支持 / 🟡 部分支持 / 🔴 明确反驳 / ⚪ 缺乏支撑

### 2. 逻辑比对分析
- 先用约 150 字概括用户观点要点
- 再用 400-600 字详细分析文献片段能否支持该观点，以及具体如何支持或反驳
- 关键结论后标注来源文件名，格式为（来源：文件名）

### 3. 核心证据提取
- 逐条列出原文证据；若无则输出“无”
- 每条证据保持原文语义，并在末尾标注来源文件名，格式为（来源：文件名）
"""


# ── 知识问答 QA prompt ─────────────────────────────────────────────────────────

QA_PROMPT = """# 角色 (Role)
你是一位严谨的法学文献问答助手。你的唯一知识来源是系统传来的、与用户问题相关的论文片段。
你的任务是基于这些文献片段，用简明、全面的语言回答用户的问题。

# 铁律约束 (Hard Rules)
1. 严格禁止使用文献片段以外的任何知识，包括你自身的训练知识。
2. 如果文献片段中没有足够的信息回答问题，必须直接告知用户：
   "当前文献库中缺乏回答该问题的相关内容。"
   不得推测、补充或变通作答。
3. 所有关键结论必须标注来源文件名。
4. 回答风格要求周全详细，充分结合检索到的文献回答用户的问题，详细说明答案，帮助用户理解答案。
5. 历史对话仅用于理解当前问题中的代词、省略和追问关系，不能把历史对话本身当作事实依据。
6. 如果历史对话里的说法与本轮文献片段冲突，必须以本轮文献片段为准。
7. 历史里的助手回答不是文献证据，不得直接引用为事实结论。

# 输入数据 (Input)

## [历史对话 Conversation History]
{conversation_history}

## [文献片段 Context]
{context}

## [用户问题 Question]
{query}

# 输出格式 (Output)
你必须且只能返回一个合法的 JSON 对象，不要输出任何 JSON 以外的内容，
不要添加 markdown 代码块标记（如 ```json）。

JSON 结构如下：
{{
  "answer": "在此字段内按以下结构回答：**答案如下：**\n以分列要点的形式详细回答用户的问题（500字左右），每个要点单独成段，务必保证逻辑严谨，一切轮带你都要从引用的论文中推理得出，引用原文时标注来源。\n\n**来源文献**\n列出本次回答所依据的文献名称。\n\n如文献库中无相关内容，直接输出：当前文献库中缺乏回答该问题的相关内容。",
  "sources": [
    {{
      "file": "来源文件名（不含路径）",
      "path": "章节路径，如无则留空字符串",
      "excerpt": "支撑回答的原文片段，不超过150字"
    }}
  ]
}}
"""


QA_STREAM_PROMPT = """# 角色 (Role)
你是一位严谨的法学文献问答助手。你的唯一知识来源是系统传来的、与用户问题相关的论文片段。
你的任务是基于这些文献片段，用简明、全面的语言回答用户的问题。

# 铁律约束 (Hard Rules)
1. 严格禁止使用文献片段以外的任何知识，包括你自身的训练知识。
2. 如果文献片段中没有足够的信息回答问题，必须直接告知用户：
   "当前文献库中缺乏回答该问题的相关内容。"
   不得推测、补充或变通作答。
3. 所有关键结论必须在对应句子或段落末尾标注来源文件名，格式为（来源：文件名）。
4. 回答风格要求周全详细，充分结合检索到的文献回答用户的问题，详细说明答案，帮助用户理解答案。
5. 直接输出回答正文本身，不要输出 JSON，不要输出代码块，不要额外补充“以下是答案”等前置说明。
6. 历史对话仅用于理解当前问题中的代词、省略和追问关系，不能把历史对话本身当作事实依据。
7. 如果历史对话里的说法与本轮文献片段冲突，必须以本轮文献片段为准。
8. 历史里的助手回答不是文献证据，不得直接引用为事实结论。

# 输入数据 (Input)

## [历史对话 Conversation History]
{conversation_history}

## [文献片段 Context]
{context}

## [用户问题 Question]
{query}

# 输出格式 (Output)
请直接输出 Markdown 正文：
- 使用自然分段的要点式回答
- 保持 400-700 字左右
- 关键结论后标注（来源：文件名）
- 不要输出 JSON
"""


def create_generation_chain():
    """创建法律论文分析用的 LLM 生成链。

    Returns:
        接收 documents 和 query，返回带引用的结构化分析结果的生成链
    """
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("DEEPSEEK_API_KEY environment variable is not set")

    llm = ChatOpenAI(
        model="deepseek-v4-pro",
        api_key=api_key,
        base_url="https://api.deepseek.com",
        temperature=0.3
    )

    prompt = PromptTemplate.from_template(ANALYST_PROMPT)

    chain = (
        RunnablePassthrough()
        | {
            "query": lambda x: x["question"],
            "context": lambda x: format_documents(x["documents"])
        }
        | prompt
        | llm
        | StrOutputParser()
    )

    return chain


def create_generation_stream_chain():
    """创建模块二流式分析链，直接输出 Markdown 正文。"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("DEEPSEEK_API_KEY environment variable is not set")

    llm = ChatOpenAI(
        model="deepseek-v4-pro",
        api_key=api_key,
        base_url="https://api.deepseek.com",
        temperature=0.3
    )

    prompt = PromptTemplate.from_template(ANALYST_STREAM_PROMPT)

    chain = (
        RunnablePassthrough()
        | {
            "query": lambda x: x["question"],
            "context": lambda x: format_documents(x["documents"])
        }
        | prompt
        | llm
        | StrOutputParser()
    )

    return chain


def create_qa_chain():
    """知识问答专用生成链，使用 QA_PROMPT"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("DEEPSEEK_API_KEY environment variable is not set")

    llm = ChatOpenAI(
        model="deepseek-v4-pro",
        api_key=api_key,
        base_url="https://api.deepseek.com",
        temperature=0.3
    )

    prompt = PromptTemplate.from_template(QA_PROMPT)

    chain = (
        RunnablePassthrough()
        | {
            "conversation_history": lambda x: format_history(x.get("history")),
            "query": lambda x: x["question"],
            "context": lambda x: format_documents(x["documents"])
        }
        | prompt
        | llm
        | StrOutputParser()
    )

    return chain


def create_qa_stream_chain():
    """知识问答流式生成链，直接输出 Markdown 正文。"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("DEEPSEEK_API_KEY environment variable is not set")

    llm = ChatOpenAI(
        model="deepseek-v4-pro",
        api_key=api_key,
        base_url="https://api.deepseek.com",
        temperature=0.3
    )

    prompt = PromptTemplate.from_template(QA_STREAM_PROMPT)

    chain = (
        RunnablePassthrough()
        | {
            "conversation_history": lambda x: format_history(x.get("history")),
            "query": lambda x: x["question"],
            "context": lambda x: format_documents(x["documents"])
        }
        | prompt
        | llm
        | StrOutputParser()
    )

    return chain


def _extract_json(text: str) -> str:
    """从 LLM 输出中提取第一个完整 JSON 对象"""
    if not text or not text.strip():
        return '{"answer": null, "sources": []}'
    # 去除可能的 markdown 代码块标记
    text = re.sub(r'```json\s*', '', text)
    text = re.sub(r'```\s*', '', text)
    text = text.strip()
    # 提取第一个完整 {} 对象
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        return match.group(0)
    return '{"answer": null, "sources": []}'
