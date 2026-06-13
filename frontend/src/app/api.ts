/**
 * API client for PaperMiner backend.
 *
 * 开发环境默认走 Vite 的 /api 代理；
 * 桌面/生产环境默认走同源请求。
 */

// ─── Types ────────────────────────────────────────────────────────────────────

export interface RetrievedDocument {
  id: string;
  source: string;        // 文件名
  similarity: number;     // reranker 相关度分数
  text: string;          // 页面内容
  path?: string;         // 标题元数据
}

export interface Source {
  file: string;
  path: string;
  excerpt: string;
}

export interface AnswerResponse {
  answer: string;
  sources: Source[];
}

export type AnswerStreamEvent =
  | { type: "start"; request_id: string; mode: string }
  | { type: "retrieval"; docs_count: number; used_fallback: boolean }
  | { type: "warning"; message: string }
  | { type: "content_delta"; delta: string }
  | { type: "sources"; sources: Source[] }
  | { type: "error"; message: string }
  | { type: "done" };

export type RetrieveStreamEvent =
  | { type: "start"; request_id: string }
  | { type: "retrieval"; results: RetrievedDocument[]; used_fallback: boolean }
  | { type: "warning"; message: string }
  | { type: "content_delta"; delta: string }
  | { type: "sources"; sources: Source[] }
  | { type: "error"; message: string }
  | { type: "done" };

export interface FolderNode {
  id: string;
  name: string;
  parent_id?: string | null;
  is_system?: boolean;
  children?: FolderNode[];
  /** 文件节点专属：完整文件名（带.pdf后缀），仅 type === "file" 时有值 */
  filename?: string;
  /** 文件节点专属：所属文件夹ID，仅 type === "file" 时有值 */
  folder_id?: string;
  /** 文件节点专属：处理状态，仅 type === "file" 时有值 */
  status?: "queued" | "processing" | "ready";
}

export type DocumentStatus =
  | "queued"
  | "processing"
  | "ready"
  | "failed"
  | "deleting"
  | "delete_failed"
  | "pending";

export interface DocumentRecord {
  id: string;
  title: string;
  addedDate: string;
  status: DocumentStatus;
  folder_id: string;
}

export interface DocumentLibraryResponse {
  folders: FolderNode[];
  documents: DocumentRecord[];
}

export interface UploadResponse {
  status: DocumentStatus;
  paper_id: string;
}

export interface SettingsProviderStatus {
  env_name: string;
  configured: boolean;
  masked: string | null;
}

export interface BootstrapResponse {
  version: string;
  mode: string;
  configuration_complete: boolean;
  frontend_ready: boolean;
  migration: {
    available: boolean;
    has_legacy_env: boolean;
    has_legacy_data: boolean;
    imported_env: boolean;
    imported_registry: boolean;
  };
  settings_status: Record<string, SettingsProviderStatus>;
  directories: {
    root: string;
    data: string;
    config: string;
    logs: string;
    frontend_dist: string;
  };
}

export interface SettingsStatusResponse {
  configuration_complete: boolean;
  env_path: string;
  providers: Record<string, SettingsProviderStatus>;
}

export interface ValidateProviderResult {
  configured: boolean;
  valid: boolean | null;
  message: string;
}

export interface ValidateApiKeysResponse {
  results: Record<string, ValidateProviderResult>;
}

export interface SessionHistory {
  id: string;
  title: string;
  createdAt: number;
  memoryAnchorId?: string | null;
  memoryScopeSignature?: string | null;
  messages: Array<{
    id: string;
    type: "user" | "assistant";
    content: string;
    sources?: Source[];
  }>;
  isEditing?: boolean;
}

export interface HistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface OpinionHistoryItem {
  id: string;
  query: string;
  results: RetrievedDocument[];
  analysis: string | null;
  analysis_sources: Source[] | null;
  topK: number;
  timestamp: number;
}

// ─── Client ───────────────────────────────────────────────────────────────────

const API_BASE_URL = import.meta.env.DEV
  ? import.meta.env.VITE_API_BASE_URL ?? ""
  : "";

function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(apiUrl(path));
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

async function patch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

async function del<T>(path: string): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method: "DELETE",
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

// ─── API Functions ─────────────────────────────────────────────────────────────

/**
 * POST /api/retrieve
 * 观点搜索：向量检索 + Jina rerank + LLM 分析
 */
export async function fetchRetrieve(
  query: string,
  topK: number = 5,
  paperIds?: string[]
): Promise<{
  results: RetrievedDocument[];
  analysis: string | null;
  analysis_sources: Source[] | null;
}> {
  const body: Record<string, unknown> = {
    query,
    top_k: topK,
  };
  if (paperIds && paperIds.length > 0) {
    body.paper_ids = paperIds;
  }
  const data = await post<{
    results: RetrievedDocument[];
    analysis: string | null;
    analysis_sources: Source[] | null;
  }>("/api/retrieve", body);
  return data;
}

export async function streamRetrieve(
  query: string,
  topK: number = 5,
  paperIds: string[] = [],
  options: {
    onEvent: (event: RetrieveStreamEvent) => void;
    signal?: AbortSignal;
  }
): Promise<void> {
  const { onEvent, signal } = options;
  const res = await fetch(apiUrl("/api/retrieve"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Accept": "application/x-ndjson",
      "X-Response-Mode": "stream",
    },
    body: JSON.stringify({
      query,
      top_k: topK,
      paper_ids: paperIds,
    }),
    signal,
  });

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }

  if (!res.body) {
    throw new Error("当前环境不支持流式响应");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      onEvent(JSON.parse(trimmed) as RetrieveStreamEvent);
    }
  }

  buffer += decoder.decode();
  const trailing = buffer.trim();
  if (trailing) {
    onEvent(JSON.parse(trailing) as RetrieveStreamEvent);
  }
}

/**
 * POST /api/answer
 * 知识问答：RAG 生成答案
 */
export async function fetchAnswer(
  question: string,
  paperIds: string[] = [],
  mode: string = "qa",
  history: HistoryMessage[] = []
): Promise<{ answer: string; sources: Source[] }> {
  return post<{ answer: string; sources: Source[] }>("/api/answer", {
    question,
    paper_ids: paperIds,
    mode,
    history,
  });
}

export async function streamAnswer(
  question: string,
  paperIds: string[] = [],
  options: {
    history?: HistoryMessage[];
    mode?: string;
    sessionId?: string | null;
    onEvent: (event: AnswerStreamEvent) => void;
  }
): Promise<void> {
  const { history = [], mode = "qa", sessionId, onEvent } = options;
  const res = await fetch(apiUrl("/api/answer"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Accept": "application/x-ndjson",
      "X-Response-Mode": "stream",
      ...(sessionId ? { "X-Session-Id": sessionId } : {}),
    },
    body: JSON.stringify({
      question,
      paper_ids: paperIds,
      mode,
      history,
    }),
  });

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }

  if (!res.body) {
    throw new Error("当前环境不支持流式响应");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      onEvent(JSON.parse(trimmed) as AnswerStreamEvent);
    }
  }

  buffer += decoder.decode();
  const trailing = buffer.trim();
  if (trailing) {
    onEvent(JSON.parse(trailing) as AnswerStreamEvent);
  }
}

/**
 * GET /api/documents
 * 文档库列表（真实请求）
 */
export async function fetchDocuments(): Promise<DocumentLibraryResponse> {
  return get<DocumentLibraryResponse>("/api/documents");
}

/**
 * POST /api/upload
 * PDF 文件上传（真实请求）
 */
export async function fetchUpload(file: File): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(apiUrl("/api/upload"), {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<UploadResponse>;
}

/**
 * POST /api/folders
 * 新建文件夹
 */
export async function createFolder(name: string, parentId?: string): Promise<FolderNode> {
  return post<FolderNode>("/api/folders", {
    name,
    parent_id: parentId ?? null,
  });
}

/**
 * PATCH /api/folders/{folder_id}
 * 重命名文件夹
 */
export async function renameFolder(folderId: string, name: string): Promise<FolderNode> {
  return patch<FolderNode>(`/api/folders/${folderId}`, { name });
}

/**
 * DELETE /api/folders/{folder_id}
 * 删除文件夹
 */
export async function deleteFolder(folderId: string): Promise<{ deleted_folders: string[]; moved_papers: string[] }> {
  return del<{ deleted_folders: string[]; moved_papers: string[] }>(`/api/folders/${folderId}`);
}

/**
 * PATCH /api/documents/{paper_id}/folder
 * 将文档移入指定文件夹
 */
export async function movePaperToFolder(paperId: string, folderId: string): Promise<Record<string, unknown>> {
  return patch<Record<string, unknown>>(`/api/documents/${paperId}/folder`, { folder_id: folderId });
}

/**
 * DELETE /api/documents/{paper_id}
 * 删除文档
 *
 * 后端模块A返回结构：
 * - 成功: { status: "deleted", delete_status: "completed", detail, paper_id, ... }
 * - 失败: HTTP 409/500，body为 { detail: string }
 */
export interface DeleteDocumentResponse {
  status: "deleted";
  delete_status: string;
  detail: string;
  paper_id?: string;
  filename?: string;
  vectors_before?: number;
  vectors_after?: number;
  local_deleted?: boolean;
  md5_deleted?: boolean;
  md5_msg?: string;
}

export async function deleteDocument(paperId: string): Promise<DeleteDocumentResponse> {
  return del<DeleteDocumentResponse>(`/api/documents/${paperId}`);
}

/**
 * DELETE /api/documents/batch
 * 批量删除文档，返回成功与失败列表
 */
export interface BatchDeleteResponse {
  deleted: string[];
  failed: { paper_id: string; reason: string }[];
}

export async function batchDeleteDocuments(paperIds: string[]): Promise<BatchDeleteResponse> {
  const res = await fetch(apiUrl("/api/documents/batch"), {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paper_ids: paperIds }),
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<BatchDeleteResponse>;
}

/**
 * POST /api/documents/{paper_id}/retry
 * 重试失败的文档处理
 */
export async function retryDocument(paperId: string): Promise<UploadResponse> {
  const res = await fetch(apiUrl(`/api/documents/${paperId}/retry`), {
    method: "POST",
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const json = await res.json();
      if (json && typeof json === "object" && "detail" in json) {
        message = (json as { detail: string }).detail;
      }
    } catch {
      // 使用状态文本作为回退
    }
    throw new Error(message);
  }
  return res.json() as Promise<UploadResponse>;
}

/**
 * 轮询文档状态直到完成或失败
 *
 * @param paperId 文档 ID
 * @param onStatusChange 状态变化回调
 * @param intervalMs 轮询间隔（默认 3000ms）
 * @param maxAttempts 最大轮询次数（默认 60）
 */
export async function pollDocumentStatus(
  paperId: string,
  onStatusChange: (status: DocumentStatus) => void,
  intervalMs: number = 3000,
  maxAttempts: number = 0
): Promise<void> {
  let attempts = 0;

  const poll = async (): Promise<void> => {
    if (maxAttempts > 0 && attempts >= maxAttempts) {
      return;
    }
    attempts++;

    try {
      const data = await fetchDocuments();
      const doc = data.documents.find((d) => d.id === paperId);
      if (doc) {
        onStatusChange(doc.status);
        if (doc.status === "ready" || doc.status === "failed" || doc.status === "delete_failed") {
          return;
        }
      } else {
        return;
      }
      // 继续轮询
      await new Promise((resolve) => setTimeout(resolve, intervalMs));
      await poll();
    } catch {
      // 出错时继续轮询
      await new Promise((resolve) => setTimeout(resolve, intervalMs));
      await poll();
    }
  };

  await poll();
}

export async function fetchBootstrap(): Promise<BootstrapResponse> {
  return get<BootstrapResponse>("/api/app/bootstrap");
}

export async function fetchSettingsStatus(): Promise<SettingsStatusResponse> {
  return get<SettingsStatusResponse>("/api/settings/status");
}

export async function saveApiKeys(payload: {
  deepseek?: string;
  zhipu?: string;
  siliconflow?: string;
  mineru?: string;
}): Promise<SettingsStatusResponse> {
  return post<SettingsStatusResponse>("/api/settings/api-keys", payload);
}

export async function validateApiKeys(payload: {
  deepseek?: string;
  zhipu?: string;
  siliconflow?: string;
  mineru?: string;
} = {}): Promise<ValidateApiKeysResponse> {
  return post<ValidateApiKeysResponse>("/api/settings/validate", payload);
}

export async function importLegacyState(overwrite = false): Promise<{
  ok: boolean;
  copied_env: boolean;
  copied_data: boolean;
  target_root: string;
  migration: BootstrapResponse["migration"];
  configuration_complete: boolean;
}> {
  return post("/api/app/migrate", { overwrite });
}

export async function fetchOpinionHistory(): Promise<OpinionHistoryItem[]> {
  return get<OpinionHistoryItem[]>("/api/history/opinion");
}

export async function saveOpinionHistory(items: OpinionHistoryItem[]): Promise<{ ok: boolean }> {
  return post("/api/history/opinion", items);
}

export async function fetchQaHistory(): Promise<SessionHistory[]> {
  return get<SessionHistory[]>("/api/history/qa");
}

export async function saveQaHistory(items: SessionHistory[]): Promise<{ ok: boolean }> {
  return post("/api/history/qa", items);
}

export async function fetchQaCurrent(): Promise<{ id: string | null }> {
  return get<{ id: string | null }>("/api/history/qa/current");
}

export async function saveQaCurrent(id: string | null): Promise<{ ok: boolean }> {
  return post("/api/history/qa/current", { id });
}
