import React, { useState } from "react";
import { Bot, Send } from "lucide-react";
import { api } from "../api/client";

export function AiAdvisorCard() {
  const [nodeId, setNodeId] = useState<"node_1" | "node_2">("node_1");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    mode: string;
    provider: string;
    advisory: string;
    recommended_actions: string[];
    disclaimer: string;
  } | null>(null);

  const handleAsk = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.askAiAdvisor(nodeId);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI analysis failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-emerald-500/15 text-emerald-500">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-bold">Local ML Diagnostic Summary</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Local explanation of anomaly scores and sensor health; no external AI service
            </p>
          </div>
        </div>

        <select
          value={nodeId}
          onChange={(e) => setNodeId(e.target.value as "node_1" | "node_2")}
          className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
        >
          <option value="node_1">Analyze Node 1</option>
          <option value="node_2">Analyze Node 2</option>
        </select>
      </div>

      <form onSubmit={handleAsk} className="flex flex-wrap gap-2">
        <button
          type="submit"
          disabled={loading}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold"
        >
          <Send className="w-3.5 h-3.5" />
          {loading ? "Summarizing..." : "Summarize Current Telemetry"}
        </button>
      </form>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500">
          {error}
        </div>
      )}

      {result && (
        <div className="p-4 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-indigo-500">{result.provider}</span>
            <span className="px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-800 font-mono text-[10px] uppercase">
              {result.mode}
            </span>
          </div>
          <p className="text-sm text-slate-800 dark:text-slate-200 whitespace-pre-line leading-relaxed">
            {result.advisory}
          </p>
          {result.recommended_actions.length > 0 && (
            <ul className="space-y-1 pt-2 border-t border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300">
              {result.recommended_actions.map((act, i) => (
                <li key={i}>• {act}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
