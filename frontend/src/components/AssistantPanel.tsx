import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  confirmAiAction,
  getAssistantHistory,
  postAssistantMessage,
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { AiAction, AiMessage, LayoutSummary } from "../types/api";

interface AssistantPanelProps {
  token: string;
  projectId: string;
  layouts: LayoutSummary[];
  onActionExecuted: () => Promise<void> | void;
  onClose: () => void;
}

function formatIntentBadge(intent: string): string {
  return intent.replaceAll("_", " ");
}

export function AssistantPanel({
  token,
  projectId,
  layouts,
  onActionExecuted,
  onClose,
}: AssistantPanelProps) {
  const { language, t, tList } = useI18n();
  const [messages, setMessages] = useState<AiMessage[]>([]);
  const [actions, setActions] = useState<AiAction[]>([]);
  const [selectedLayoutId, setSelectedLayoutId] = useState<string>(layouts[0]?.id ?? "");
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const starterPrompts = tList("assistant.starterPrompts");

  function formatActionStatus(status: AiAction["status"]): {
    label: string;
    className: string;
  } {
    switch (status) {
      case "confirmed_executed":
        return {
          label: t("assistant.confirmedExecuted"),
          className: "bg-emerald-50 text-emerald-700 border-emerald-200",
        };
      case "rejected":
        return {
          label: t("assistant.rejected"),
          className: "bg-slate-100 text-slate-600 border-slate-200",
        };
      case "failed":
        return {
          label: t("assistant.failed"),
          className: "bg-rose-50 text-rose-700 border-rose-200",
        };
      default:
        return {
          label: t("assistant.awaitingConfirm"),
          className: "bg-amber-50 text-amber-800 border-amber-200",
        };
    }
  }

  useEffect(() => {
    if (!selectedLayoutId && layouts.length > 0) {
      setSelectedLayoutId(layouts[0].id);
    }
  }, [layouts, selectedLayoutId]);

  const loadHistory = useCallback(async () => {
    setError(null);
    try {
      const history = await getAssistantHistory(token, projectId);
      setMessages(history.messages);
      setActions(history.actions);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load assistant history.");
    } finally {
      setLoading(false);
    }
  }, [token, projectId]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  async function submitPrompt(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const turn = await postAssistantMessage(token, projectId, {
        content: trimmed,
        source_layout_id: selectedLayoutId || null,
        language,
      });
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      if (turn.pending_action) {
        const pending = turn.pending_action;
        setActions((prev) => [pending, ...prev]);
      }
      setPrompt("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach AI assistant.");
    } finally {
      setSending(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitPrompt(prompt);
  }

  async function handleConfirmDecision(actionId: string, decision: "confirm" | "reject") {
    setBusyActionId(actionId);
    setError(null);
    setNotice(null);
    try {
      const res = await confirmAiAction(token, actionId, { decision });
      setActions((prev) => prev.map((a) => (a.id === res.action.id ? res.action : a)));
      setNotice(res.message);
      if (decision === "confirm") {
        await onActionExecuted();
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Action confirmation failed.");
      }
    } finally {
      setBusyActionId(null);
    }
  }

  return (
    <aside
      aria-label={t("assistant.title")}
      className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm"
    >
      <div className="flex items-start justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{t("assistant.title")}</h3>
          <p className="text-[11px] text-slate-600">{t("assistant.subtitle")}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("assistant.closeBtn")}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-100"
        >
          {t("assistant.closeBtn")}
        </button>
      </div>

      {layouts.length > 0 && (
        <div className="border-b border-slate-100 bg-white px-4 py-2">
          <label htmlFor="ai-focus-layout" className="block text-[11px] font-medium text-slate-600">
            Layout context
          </label>
          <select
            id="ai-focus-layout"
            value={selectedLayoutId}
            onChange={(e) => setSelectedLayoutId(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs text-slate-800"
          >
            {layouts.map((lay) => (
              <option key={lay.id} value={lay.id}>
                {lay.name} (v{lay.version} • {lay.status})
              </option>
            ))}
          </select>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mx-4 mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="mx-4 mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      <div className="max-h-96 space-y-3 overflow-y-auto px-4 py-3">
        {loading ? (
          <p className="text-xs text-slate-500">{t("assistant.loadingHistory")}</p>
        ) : messages.length === 0 ? (
          <div className="space-y-2 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-700">{t("assistant.emptyState")}</p>
            <p className="text-[11px] font-medium text-slate-500">{t("assistant.promptsLabel")}</p>
            <div className="flex flex-wrap gap-1.5">
              {starterPrompts.map((sample) => (
                <button
                  key={sample}
                  type="button"
                  onClick={() => void submitPrompt(sample)}
                  className="rounded-full border border-slate-300 bg-white px-2.5 py-1 text-[11px] text-slate-700 hover:bg-slate-100"
                >
                  {sample}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => {
            const isUser = m.role === "user";
            const sources = Array.isArray(m.tool_trace?.grounding_sources)
              ? (m.tool_trace.grounding_sources as string[])
              : [];
            const provider =
              typeof m.tool_trace?.ai_provider === "string" ? m.tool_trace.ai_provider : null;
            const aiModel =
              typeof m.tool_trace?.ai_model === "string" ? m.tool_trace.ai_model : null;
            return (
              <div
                key={m.id}
                className={`rounded-lg border px-3 py-2 text-xs ${
                  isUser
                    ? "ml-6 border-slate-200 bg-slate-900 text-white"
                    : "mr-2 border-slate-200 bg-slate-50 text-slate-800"
                }`}
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="font-semibold">{isUser ? "You" : "Smart Division AI"}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium uppercase ${
                      isUser ? "bg-slate-700 text-slate-100" : "bg-sky-100 text-sky-800"
                    }`}
                  >
                    {formatIntentBadge(m.intent)}
                  </span>
                </div>
                <p className="whitespace-pre-line leading-relaxed">{m.content}</p>
                {!isUser && (sources.length > 0 || provider) && (
                  <p className="mt-1.5 text-[10px] text-slate-500">
                    {provider && (
                      <span className="mr-2 font-medium text-slate-600">
                        Engine: {provider}
                        {aiModel ? ` (${aiModel})` : ""}
                      </span>
                    )}
                    {sources.length > 0 && <span>Sources: {sources.join(", ")}</span>}
                  </p>
                )}
              </div>
            );
          })
        )}

        {actions.length > 0 && (
          <div className="space-y-2 border-t border-slate-200 pt-2">
            <h4 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Proposed Actions ({actions.length})
            </h4>
            {actions.map((act) => {
              const badge = formatActionStatus(act.status);
              const requested = act.payload_json?.requested_change as
                | Record<string, unknown>
                | undefined;
              return (
                <div
                  key={act.id}
                  className="space-y-2 rounded-lg border border-slate-200 bg-white p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{act.action_type}</span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${badge.className}`}
                    >
                      {badge.label}
                    </span>
                  </div>
                  {requested && (
                    <pre className="overflow-x-auto rounded bg-slate-50 p-1.5 text-[10px] text-slate-700">
                      {JSON.stringify(requested, null, 2)}
                    </pre>
                  )}
                  {act.status === "pending_confirmation" && (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busyActionId === act.id}
                        onClick={() => void handleConfirmDecision(act.id, "confirm")}
                        className="flex-1 rounded-md bg-emerald-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                      >
                        {busyActionId === act.id ? "..." : t("assistant.confirmExecuteBtn")}
                      </button>
                      <button
                        type="button"
                        disabled={busyActionId === act.id}
                        onClick={() => void handleConfirmDecision(act.id, "reject")}
                        className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        {t("assistant.rejectBtn")}
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <form
        onSubmit={handleFormSubmit}
        className="border-t border-slate-200 bg-slate-50 px-4 py-3"
      >
        <div className="flex gap-2">
          <input
            type="text"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={t("assistant.inputPlaceholder")}
            aria-label={t("assistant.inputLabel")}
            className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={sending || !prompt.trim()}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {sending ? t("assistant.sendingBtn") : t("assistant.sendBtn")}
          </button>
        </div>
        <p className="mt-1.5 text-[10px] text-slate-500">{t("assistant.helpDisclaimer")}</p>
      </form>
    </aside>
  );
}
