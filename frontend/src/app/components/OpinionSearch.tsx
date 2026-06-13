import { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import ReactMarkdown from 'react-markdown';
import { PanelLeftClose, PanelLeftOpen, Search, History, Filter } from 'lucide-react';
import {
  fetchOpinionHistory,
  saveOpinionHistory,
  streamRetrieve,
  type OpinionHistoryItem,
  type RetrievedDocument,
  type Source,
} from '../api';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { DocumentSelectionModal } from './DocumentSelectionModal';

/** 历史记录快照：包含查询词、结果、分析结论、TopK、时间戳 */
type HistoryItem = OpinionHistoryItem;

export function OpinionSearch() {
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [hasSearched, setHasSearched] = useState(false);
  const [results, setResults] = useState<RetrievedDocument[]>([]);
  const [visibleResults, setVisibleResults] = useState<RetrievedDocument[]>([]);
  const [analysis, setAnalysis] = useState<string | null>(null);
  const [analysisSources, setAnalysisSources] = useState<Source[] | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [topK, setTopK] = useState<number>(5);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const revealTimersRef = useRef<ReturnType<typeof setTimeout>[]>([]);
  const streamAbortRef = useRef<AbortController | null>(null);
  const activeSearchIdRef = useRef(0);

  useEffect(() => {
    fetchOpinionHistory()
      .then((data: HistoryItem[]) => {
        setHistory(data);
        if (data.length > 0) setCurrentHistoryId(data[0].id);
      })
      .catch(() => {});
  }, []);
  /** 当前高亮的历史记录 ID */
  const [currentHistoryId, setCurrentHistoryId] = useState<string | null>(null);
  /** 文献范围筛选：paper_id 数组，[] 代表全选 */
  const [selectedScope, setSelectedScope] = useState<string[]>([]);
  const [scopeModalOpen, setScopeModalOpen] = useState(false);
  /** 输入区是否折叠为单行摘要条 */
  const [isInputCollapsed, setIsInputCollapsed] = useState(false);
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    id: string;
  } | null>(null);

  const persistHistory = async (items: HistoryItem[]) => {
    await saveOpinionHistory(items);
    setHistory(items);
  };

  const clearRevealTimers = () => {
    revealTimersRef.current.forEach((timer) => clearTimeout(timer));
    revealTimersRef.current = [];
  };

  const cancelActiveStream = () => {
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    activeSearchIdRef.current += 1;
  };

  const revealAllResults = (nextResults?: RetrievedDocument[]) => {
    clearRevealTimers();
    setVisibleResults(nextResults ?? results);
  };

  const scheduleResultReveal = (nextResults: RetrievedDocument[], searchId: number) => {
    clearRevealTimers();
    if (nextResults.length === 0) {
      setVisibleResults([]);
      return;
    }
    setVisibleResults(nextResults.slice(0, 1));
    nextResults.slice(1).forEach((_, index) => {
      const timer = setTimeout(() => {
        if (activeSearchIdRef.current !== searchId) return;
        setVisibleResults(nextResults.slice(0, index + 2));
      }, (index + 1) * 200);
      revealTimersRef.current.push(timer);
    });
  };

  useEffect(() => {
    return () => {
      clearRevealTimers();
      streamAbortRef.current?.abort();
    };
  }, []);

  const handleSearch = async () => {
    if (!searchQuery.trim()) return;
    cancelActiveStream();
    clearRevealTimers();

    const searchId = activeSearchIdRef.current;
    const controller = new AbortController();
    streamAbortRef.current = controller;
    const finalQuery = searchQuery.trim();

    setIsLoading(true);
    setIsStreaming(true);
    setError(null);
    setWarning(null);
    setResults([]);
    setVisibleResults([]);
    setAnalysis(null);
    setAnalysisSources(null);
    setHasSearched(true);
    setIsInputCollapsed(true);

    let retrievedResults: RetrievedDocument[] = [];
    let finalAnalysis: string | null = null;
    let finalSources: Source[] | null = null;
    let doneReceived = false;

    try {
      const appendAnalysisNotice = (message: string) => {
        finalAnalysis = finalAnalysis
          ? `${finalAnalysis}\n\n> 系统提示：${message}`
          : `> 系统提示：${message}`;
        setAnalysis(finalAnalysis);
      };

      await streamRetrieve(
        finalQuery,
        topK,
        selectedScope.length > 0 ? selectedScope : [],
        {
          signal: controller.signal,
          onEvent: (event) => {
            if (activeSearchIdRef.current !== searchId) return;

            if (event.type === "retrieval") {
              retrievedResults = event.results ?? [];
              setResults(retrievedResults);
              scheduleResultReveal(retrievedResults, searchId);
              return;
            }
            if (event.type === "warning") {
              setWarning(event.message);
              return;
            }
            if (event.type === "content_delta") {
              finalAnalysis = `${finalAnalysis ?? ""}${event.delta}`;
              setAnalysis(finalAnalysis);
              return;
            }
            if (event.type === "sources") {
              finalSources = event.sources ?? [];
              setAnalysisSources(finalSources);
              return;
            }
            if (event.type === "error") {
              appendAnalysisNotice(event.message);
              return;
            }
            if (event.type === "done") {
              doneReceived = true;
            }
          },
        }
      );

      if (activeSearchIdRef.current !== searchId) return;

      revealAllResults(retrievedResults);

      if (doneReceived) {
        const newItem: HistoryItem = {
          id: crypto.randomUUID(),
          query: finalQuery,
          results: retrievedResults,
          analysis: finalAnalysis,
          analysis_sources: finalSources,
          topK,
          timestamp: Date.now(),
        };
        const deduped = [newItem, ...history.filter((h: HistoryItem) => h.query !== newItem.query)].slice(0, 30);
        await persistHistory(deduped);
        setCurrentHistoryId(newItem.id);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }

      const message = err instanceof Error ? err.message : "检索失败，请重试";
      if (finalAnalysis || retrievedResults.length > 0) {
        setWarning((prev) => prev ?? message);
        finalAnalysis = finalAnalysis
          ? `${finalAnalysis}\n\n> 系统提示：${message}`
          : `> 系统提示：${message}`;
        setAnalysis(finalAnalysis);
      } else {
        setError(message);
      }
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null;
      }
      if (activeSearchIdRef.current === searchId) {
        setIsLoading(false);
        setIsStreaming(false);
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSearch();
    }
  };

  /** 点击历史记录：同时恢复 query、results、analysis、topK */
  const handleHistoryClick = (item: HistoryItem) => {
    cancelActiveStream();
    clearRevealTimers();
    setSearchQuery(item.query);
    setResults(item.results);
    setVisibleResults(item.results);
    setAnalysis(item.analysis ?? null);
    setAnalysisSources(item.analysis_sources ?? null);
    setWarning(null);
    setIsStreaming(false);
    setIsLoading(false);
    setTopK(item.topK);
    setCurrentHistoryId(item.id);
    setHasSearched(true);
    setError(null);
    setIsInputCollapsed(false);
  };

    /** TopK 切换：仅更新状态，不触发检索 */
  const handleTopKChange = (newTopK: number) => {
    setTopK(newTopK);
  };

  const handleDeleteHistory = async (id: string) => {
    const newHistory = history.filter((h: HistoryItem) => h.id !== id);
    await persistHistory(newHistory);
    setContextMenu(null);
  };

  const handleContextMenu = (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    setContextMenu({ x: e.clientX, y: e.clientY, id });
  };

  /** 新建检索：保存当前状态（如有），然后重置工作区 */
  const handleNewSearch = async () => {
    cancelActiveStream();
    clearRevealTimers();
    const hasContent = searchQuery.trim() || results.length > 0;
    if (hasContent) {
      const newItem: HistoryItem = {
        id: crypto.randomUUID(),
        query: searchQuery.trim(),
        results,
        analysis: analysis ?? null,
        analysis_sources: analysisSources ?? null,
        topK,
        timestamp: Date.now(),
      };
      // 追加到最前，去重（同 query 保留更新的那条），最多 30 条
      const deduped = [newItem, ...history.filter((h: HistoryItem) => h.query !== newItem.query)].slice(0, 30);
      await persistHistory(deduped);
    }
    setSearchQuery("");
    setResults([]);
    setVisibleResults([]);
    setAnalysis(null);
    setAnalysisSources(null);
    setWarning(null);
    setIsLoading(false);
    setIsStreaming(false);
    setCurrentHistoryId(null);
    setHasSearched(false);
    setError(null);
    setIsInputCollapsed(false);
  };

  return (
    <div className="flex w-full h-full bg-white font-sans text-gray-900 overflow-hidden">
      {/* 左侧边栏 - 历史记录 */}
      <motion.div
        initial={false}
        animate={{ width: isSidebarOpen ? 320 : 64 }}
        className="h-full border-r border-sidebar-border flex flex-col overflow-hidden shrink-0 bg-[#eee8d5] z-10 whitespace-nowrap"
      >
        {/* 边栏顶部 */}
        <div className="h-12 flex items-center px-4 border-b border-sidebar-border text-gray-400">
          <AnimatePresence mode="wait">
            {isSidebarOpen && (
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="flex items-center gap-2 flex-1"
              >
                <span className="text-lg tracking-wider uppercase font-bold text-gray-500">历史搜索</span>
              </motion.div>
            )}
          </AnimatePresence>
          <button
            onClick={() => setIsSidebarOpen(!isSidebarOpen)}
            className="p-1.5 hover:bg-gray-50 rounded-md transition-colors text-gray-400 hover:text-gray-900 shrink-0 mx-auto"
            title={isSidebarOpen ? "收起历史记录" : "展开历史记录"}
          >
            {isSidebarOpen ? <PanelLeftClose size={18} strokeWidth={1.5} /> : <PanelLeftOpen size={18} strokeWidth={1.5} />}
          </button>
        </div>

        {/* 边栏内容区 */}
        <div className="flex-1 overflow-y-auto py-2">
          {isSidebarOpen ? (
            <div className="flex flex-col h-full">
              {/* 新建检索按钮 */}
              <button
                onClick={handleNewSearch}
                className="mx-4 my-2 py-2 text-[13px] text-muted-foreground hover:text-foreground rounded-lg hover:bg-gray-50 transition-colors bg-white"
              >
                + 新建检索
              </button>
              {history.length === 0 ? (
                <div className="px-3 py-4 text-[13px] text-gray-400 text-center">
                  暂无搜索历史
                </div>
              ) : (
                history.filter((item: HistoryItem) => item.id && item.query).map((item: HistoryItem) => (
                  <div
                    key={item.id}
                    onClick={() => handleHistoryClick(item)}
                    onContextMenu={(e) => handleContextMenu(e, item.id)}
                    className={`px-4 py-3 text-[13px] cursor-pointer transition-colors ${
                      currentHistoryId === item.id
                        ? "bg-sidebar-accent text-foreground"
                        : "text-muted-foreground hover:bg-sidebar-accent hover:text-foreground"
                    }`}
                  >
                    <span className="truncate block">{item.query}</span>
                  </div>
                ))
              )}
            </div>
          ) : (
            <div className="flex flex-col items-center gap-4 py-4 opacity-50 text-gray-400">
              <History size={18} strokeWidth={1.5} />
            </div>
          )}
        </div>
      </motion.div>

      {/* 右侧主工作区 */}
      <div className="h-full flex-1 flex flex-col min-w-0 bg-white">
        {/* 顶部输入区 - 带平滑高度动画 */}
        <motion.div
          initial={false}
          animate={{
            height: isInputCollapsed ? '56px' : '35%',
          }}
          transition={{ duration: 0.3, ease: 'easeInOut' }}
          className="flex items-center justify-center border-b border-gray-200/40 relative bg-[#fefdf6] shrink-0 overflow-hidden px-4 sm:px-6 lg:px-8"
        >
          <div className="w-[min(88%,96rem)] max-w-none relative flex flex-col justify-center h-full">
            {/* 单个 textarea，高度动态变化 */}
            <textarea
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              onClick={() => setIsInputCollapsed(false)}
              onFocus={() => setIsInputCollapsed(false)}
              className={`w-full text-sm md:text-base lg:text-lg text-gray-800 placeholder:text-gray-300 placeholder:italic resize-none focus:outline-none bg-transparent leading-relaxed tracking-wide transition-all duration-300 ${
                isInputCollapsed
                  ? 'h-[40px] min-h-[40px] overflow-hidden whitespace-nowrap mt-0'
                  : 'min-h-[120px] mt-4'
              }`}
              placeholder="在此输入你的论点:"
            />

            {/* 操作按钮 - 仅展开时显示 */}
            <AnimatePresence>
              {!isInputCollapsed && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  transition={{ duration: 0.3, ease: 'easeInOut' }}
                  className="flex justify-between items-end mt-4 overflow-hidden shrink-0"
                  onClick={(e) => e.stopPropagation()}
                >
                  {/* 来源选择器（左下角）*/}
                  <button
                    onClick={() => setScopeModalOpen(true)}
                    className="flex items-center gap-1.5 px-4 py-1.5 rounded-full border border-gray-200/60 text-[13px] text-gray-500 hover:bg-gray-50 hover:text-gray-900 transition-colors bg-white shadow-sm"
                  >
                    {selectedScope.length === 0
                      ? "范围：全部文献"
                      : `范围：已选 ${selectedScope.length} 篇`}
                    <Filter size={14} strokeWidth={1.5} />
                  </button>

                  {/* 操作行：TopK 选择器 + 搜索按钮 */}
                  <div className="flex items-center gap-2">
                    {/* TopK 选择器 */}
                    <div className="flex items-center gap-1.5">
                      <span className="text-[13px] text-gray-400 whitespace-nowrap">返回数量</span>
                      <Select
                        value={String(topK)}
                        onValueChange={(v) => handleTopKChange(Number(v))}
                      >
                        <SelectTrigger className="h-8 w-[70px] text-[13px] border-gray-200/60 bg-white shadow-sm">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {[3, 5, 10, 15, 20].map((n) => (
                            <SelectItem key={n} value={String(n)}>
                              {n}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    {/* 搜索按钮（右下角）*/}
                    <button
                      onClick={handleSearch}
                      disabled={!searchQuery.trim() || isLoading}
                      className="flex items-center gap-2 bg-gray-900 text-white px-6 py-2 rounded-full text-[13px] tracking-wider font-medium hover:bg-black transition-colors disabled:opacity-50 disabled:cursor-not-allowed shadow-md shadow-gray-900/10"
                    >
                      {isLoading ? "检索中..." : "搜索"} <Search size={14} strokeWidth={2} />
                    </button>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>

        {/* 底部结果区 - 点击收起输入区 */}
        <div
          className="flex-1 overflow-y-auto bg-[#fefdf6] pb-20"
          onClick={() => {
            setIsInputCollapsed(true);
            if (results.length > visibleResults.length) {
              revealAllResults();
            }
          }}
          onWheel={() => {
            if (results.length > visibleResults.length) {
              revealAllResults();
            }
          }}
        >
          <div className="w-[min(88%,110rem)] max-w-none mx-auto px-4 sm:px-6 lg:px-8 pt-4">
            {!hasSearched ? (
              <div className="flex items-center justify-center h-full min-h-[300px] text-gray-300 text-sm tracking-wide">
                <span className="opacity-100">
                  {isLoading ? "正在全力检索中......" : "等待用户输入论点ing..."}
                </span>
              </div>
            ) : error ? (
              <div className="flex items-center justify-center h-full min-h-[300px] text-red-400 text-sm">
                {error}
              </div>
            ) : (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4 }}
                className="flex flex-col"
              >
                {warning && (
                  <div className="mb-4 px-4 py-3 bg-amber-50/80 border border-amber-200/70 rounded-xl text-[13px] text-amber-800 leading-relaxed">
                    {warning}
                  </div>
                )}

                {/* LLM 观点分析卡片 */}
                {(analysis || isStreaming) && (
                  <div className="mb-6 p-5 bg-gray-50/80 border border-gray-200/60 rounded-xl font-semibold">
                    {analysis ? (
                      <ReactMarkdown>{analysis}</ReactMarkdown>
                    ) : (
                      <div className="text-sm text-gray-400 tracking-wide">正在分析中...</div>
                    )}
                  </div>
                )}

                {!!analysisSources?.length && (
                  <div className="mb-6 p-4 bg-white/80 border border-gray-200/60 rounded-xl">
                    <div className="text-[12px] text-gray-400 uppercase tracking-[0.2em] mb-3">
                      参考片段
                    </div>
                    <div className="space-y-3">
                      {analysisSources.map((source: Source, index: number) => (
                        <div key={`${source.file}-${source.path}-${index}`} className="border-l-2 border-gray-200 pl-4">
                          <div className="text-[13px] text-gray-700 font-medium">
                            {source.file}
                            {source.path ? <span className="text-gray-400 ml-2">· {source.path}</span> : null}
                          </div>
                          <p className="text-[13px] text-gray-500 leading-relaxed mt-1">{source.excerpt}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {visibleResults.map((result: RetrievedDocument, idx: number, arr: RetrievedDocument[]) => (
                  <motion.div
                    key={`${result.id}-${idx}`}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.25, ease: 'easeOut' }}
                    className={`py-8 relative group ${idx !== arr.length - 1 ? 'border-b border-gray-200/40' : ''}`}
                  >
                    {/* 元数据行 */}
                    <div className="text-[12px] text-gray-400 mb-3 font-medium tracking-wide">
                      [来源: {result.source} | 相似度: {result.similarity.toFixed(2)}]
                    </div>

                    {/* 原文 */}
                    <p className="text-gray-700 text-[15px] leading-[1.8] tracking-[0.015em] font-light">
                      {result.text}
                    </p>
                  </motion.div>
                ))}
              </motion.div>
            )}
          </div>
        </div>
      </div>

      {/* 右键菜单 */}
      {contextMenu && (
        <div
          className="fixed z-50 bg-white border border-gray-200 rounded-lg shadow-lg py-1 min-w-[120px]"
          style={{ top: contextMenu.y, left: contextMenu.x }}
        >
          <button
            onClick={() => handleDeleteHistory(contextMenu.id)}
            className="w-full px-4 py-2 text-[13px] text-red-500 hover:bg-gray-50 text-left transition-colors"
          >
            删除
          </button>
        </div>
      )}
      {/* 点击空白关闭右键菜单 */}
      {contextMenu && (
        <div
          className="fixed inset-0 z-40"
          onClick={() => setContextMenu(null)}
        />
      )}

      {/* 文献范围筛选弹窗 */}
      <DocumentSelectionModal
        isOpen={scopeModalOpen}
        onClose={() => setScopeModalOpen(false)}
        initialSelectedIds={selectedScope}
        onConfirm={(ids) => setSelectedScope(ids)}
      />
    </div>
  );
}
