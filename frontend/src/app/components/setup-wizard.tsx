import { useMemo, useState } from "react";
import {
  importLegacyState,
  saveApiKeys,
  validateApiKeys,
  type BootstrapResponse,
  type ValidateApiKeysResponse,
} from "../api";

interface SetupWizardProps {
  bootstrap: BootstrapResponse;
  onConfigured: () => Promise<void> | void;
}

type KeyField = "deepseek" | "zhipu" | "siliconflow" | "mineru";

const FIELD_LABELS: Record<KeyField, string> = {
  deepseek: "DeepSeek API Key",
  zhipu: "智谱 API Key",
  siliconflow: "SiliconFlow API Key",
  mineru: "MinerU API Key",
};

export function SetupWizard({ bootstrap, onConfigured }: SetupWizardProps) {
  const [form, setForm] = useState<Record<KeyField, string>>({
    deepseek: "",
    zhipu: "",
    siliconflow: "",
    mineru: "",
  });
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isImporting, setIsImporting] = useState(false);
  const [validation, setValidation] = useState<ValidateApiKeysResponse | null>(null);

  const configuredCount = useMemo(
    () => Object.values(bootstrap.settings_status).filter((item) => item.configured).length,
    [bootstrap.settings_status]
  );

  const handleChange = (field: KeyField, value: string) => {
    setForm((prev) => ({ ...prev, [field]: value }));
  };

  const handleSaveAndValidate = async () => {
    setIsSaving(true);
    setError(null);
    setStatusMessage(null);
    try {
      await saveApiKeys(form);
      const validationResult = await validateApiKeys();
      setValidation(validationResult);
      setStatusMessage("配置已保存。请查看下方各服务校验结果。");
      await onConfigured();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存配置失败");
    } finally {
      setIsSaving(false);
    }
  };

  const handleImportLegacy = async () => {
    setIsImporting(true);
    setError(null);
    setStatusMessage(null);
    try {
      const result = await importLegacyState();
      if (result.ok) {
        setStatusMessage("旧版数据已导入到桌面目录。");
      } else {
        setStatusMessage("没有需要导入的旧版数据。");
      }
      await onConfigured();
    } catch (err) {
      setError(err instanceof Error ? err.message : "导入旧版数据失败");
    } finally {
      setIsImporting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,#fffaf0,white_55%)] text-slate-900">
      <div className="mx-auto flex min-h-screen max-w-6xl flex-col justify-center gap-10 px-6 py-12 lg:flex-row lg:items-start">
        <section className="max-w-xl flex-1 space-y-6">
          <div className="space-y-4">
            <span className="inline-flex rounded-full bg-amber-100 px-3 py-1 text-xs font-medium tracking-[0.2em] text-amber-800">
              PAPERMINER DESKTOP BETA
            </span>
            <h1 className="text-4xl font-semibold tracking-tight">首次启动配置</h1>
            <p className="text-base leading-7 text-slate-600">
              首版桌面版仍然依赖 DeepSeek、智谱、SiliconFlow 与 MinerU 在线服务。
              请先填入你的 API Key，保存后即可进入文献库、观点搜索和知识问答。
            </p>
          </div>

          <div className="rounded-3xl border border-slate-200 bg-white/80 p-5 shadow-[0_20px_60px_rgba(15,23,42,0.06)]">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold tracking-[0.18em] text-slate-500">运行信息</h2>
              <span className="text-sm text-slate-400">v{bootstrap.version}</span>
            </div>
            <div className="mt-4 grid gap-3 text-sm text-slate-600">
              <div>当前模式：{bootstrap.mode}</div>
              <div>已配置服务：{configuredCount} / 4</div>
              <div>配置目录：{bootstrap.directories.config}</div>
              <div>数据目录：{bootstrap.directories.data}</div>
            </div>

            {bootstrap.migration.available && (
              <div className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-4">
                <div className="text-sm font-medium text-amber-900">检测到旧版仓库数据</div>
                <p className="mt-2 text-sm leading-6 text-amber-800">
                  发现旧版 `data/` 或 `.env`，可以一键导入到桌面运行目录，避免重复建库。
                </p>
                <button
                  onClick={handleImportLegacy}
                  disabled={isImporting}
                  className="mt-3 rounded-full bg-amber-900 px-4 py-2 text-sm text-white transition hover:bg-amber-800 disabled:opacity-50"
                >
                  {isImporting ? "导入中..." : "导入旧版数据"}
                </button>
              </div>
            )}
          </div>
        </section>

        <section className="w-full max-w-2xl rounded-[28px] border border-slate-200 bg-white p-6 shadow-[0_20px_60px_rgba(15,23,42,0.08)]">
          <div className="grid gap-5">
            {(["deepseek", "zhipu", "siliconflow", "mineru"] as KeyField[]).map((field) => {
              const existing = bootstrap.settings_status[field];
              const providerValidation = validation?.results[field];
              return (
                <label key={field} className="grid gap-2">
                  <span className="text-sm font-medium text-slate-700">{FIELD_LABELS[field]}</span>
                  <input
                    type="password"
                    value={form[field]}
                    onChange={(e) => handleChange(field, e.target.value)}
                    placeholder={existing?.configured ? `已保存：${existing.masked}` : "请输入 API Key"}
                    className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm outline-none transition focus:border-slate-400 focus:bg-white"
                  />
                  {providerValidation && (
                    <span
                      className={`text-xs ${
                        providerValidation.valid === false ? "text-rose-600" : "text-slate-500"
                      }`}
                    >
                      {providerValidation.message}
                    </span>
                  )}
                </label>
              );
            })}
          </div>

          {statusMessage && (
            <div className="mt-5 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              {statusMessage}
            </div>
          )}
          {error && (
            <div className="mt-5 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </div>
          )}

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-xl text-sm leading-6 text-slate-500">
              保存后会写入本地 `config/.env`。首版桌面版仍需联网调用上述服务，Windows 可能在首次安装时提示
              SmartScreen 风险，这属于未签名公测版的正常表现。
            </p>
            <button
              onClick={handleSaveAndValidate}
              disabled={isSaving}
              className="rounded-full bg-slate-900 px-5 py-3 text-sm text-white transition hover:bg-slate-800 disabled:opacity-50"
            >
              {isSaving ? "保存中..." : "保存并校验"}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
