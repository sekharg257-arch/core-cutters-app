import React, { useState } from "react";
import { BookOpen, Bot, MessageSquare, Mic, MicOff, RefreshCw, Send, Sparkles } from "lucide-react";
import { api } from "../api/client";

interface Citation {
  id: string;
  source: string;
  category: string;
  title: string;
  content: string;
  score: number;
}

export function AiAdvisorCard() {
  const [nodeId, setNodeId] = useState<"node_1" | "node_2">("node_1");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    mode: "local_deterministic" | "live_llm";
    provider: "gemini" | "local_fallback";
    model: string;
    model_used?: string;
    root_cause: string;
    sensor_fault_likelihood: string;
    severity_assessment: string;
    advisory: string;
    recommended_actions: string[];
    citations?: Citation[];
    cached?: boolean;
    disclaimer: string;
  } | null>(null);

  const [chatQuestion, setChatQuestion] = useState("");
  const [listening, setListening] = useState(false);
  const [chatLoading, setChatLoading] = useState(false);

  const handleVoiceInput = () => {
    type SpeechRecCtor = new () => {
      lang: string;
      interimResults: boolean;
      maxAlternatives: number;
      onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
      onerror: (() => void) | null;
      onend: (() => void) | null;
      start: () => void;
    };
    const w = window as unknown as {
      SpeechRecognition?: SpeechRecCtor;
      webkitSpeechRecognition?: SpeechRecCtor;
    };
    const Rec = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Rec) {
      setError("Browser SpeechRecognition is unavailable; please type your safety query.");
      return;
    }
    try {
      const rec = new Rec();
      rec.lang = "en-IN";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      setListening(true);
      rec.onresult = (evt) => {
        const transcript = evt.results?.[0]?.[0]?.transcript;
        if (transcript) setChatQuestion(transcript);
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      rec.start();
    } catch {
      setListening(false);
    }
  };
  const [chatReply, setChatReply] = useState<{
    answer: string;
    citations: Citation[];
    provider: "gemini" | "local_fallback";
    model_used: string;
    context_summary: string;
  } | null>(null);

  const handleAsk = async (e?: React.FormEvent, forceRefresh = false) => {
    if (e) e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.askAiAdvisor(nodeId, undefined, forceRefresh);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI analysis failed");
    } finally {
      setLoading(false);
    }
  };

  const handleChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatQuestion.trim()) return;
    setChatLoading(true);
    setError(null);
    try {
      const res = await api.chatWithCopilot(chatQuestion.trim(), nodeId);
      setChatReply(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Copilot query failed");
    } finally {
      setChatLoading(false);
    }
  };

  const isGemini = result?.provider === "gemini";

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-emerald-500/15 text-emerald-500">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-bold">AI Safety & RAG Regulatory Copilot</h3>
            <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
              Grounded in CMR 2017 / DGMS SOPs, 10-frame telemetry trend & Hybrid ML scores
            </p>
          </div>
        </div>

        <select
          value={nodeId}
          onChange={(e) => setNodeId(e.target.value as "node_1" | "node_2")}
          className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
        >
          <option value="node_1">Analyze Node 1</option>
          <option value="node_2">Analyze Node 2</option>
        </select>
      </div>

      <form onSubmit={(e) => void handleAsk(e, false)} className="flex flex-wrap items-center gap-2">
        <button
          type="submit"
          disabled={loading}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold"
        >
          <Sparkles className="w-3.5 h-3.5" />
          {loading ? "Running AI Diagnosis..." : "Run AI Diagnosis"}
        </button>

        {result && (
          <button
            type="button"
            disabled={loading}
            onClick={() => void handleAsk(undefined, true)}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 text-xs font-semibold"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
        )}
      </form>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500">
          {error}
        </div>
      )}

      {result && (
        <div className="p-4 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`px-2 py-0.5 rounded-full font-semibold border text-[11px] ${
                  isGemini
                    ? "bg-indigo-500/15 text-indigo-400 border-indigo-500/30"
                    : "bg-amber-500/15 text-amber-400 border-amber-500/30"
                }`}
              >
                {isGemini ? "Gemini AI" : "Local Fallback"}
              </span>
              <span className="font-mono text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                {result.model_used ?? result.model}
              </span>
              {result.cached && (
                <span className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 font-mono text-[10px] text-[#334155] dark:text-[#CBD5E1]">
                  CACHED (30s)
                </span>
              )}
            </div>
            <span className="font-mono font-semibold text-[#334155] dark:text-[#CBD5E1]">
              {result.severity_assessment}
            </span>
          </div>

          <div className="space-y-1.5">
            <div>
              <span className="font-semibold text-[#334155] dark:text-[#CBD5E1] uppercase text-[10px]">Root Cause:</span>
              <p className="text-sm text-slate-800 dark:text-slate-200 leading-relaxed mt-0.5">
                {result.root_cause}
              </p>
            </div>
            <div>
              <span className="font-semibold text-[#334155] dark:text-[#CBD5E1] uppercase text-[10px]">
                Sensor Fault Likelihood:
              </span>{" "}
              <span className="text-slate-700 dark:text-slate-300 font-medium">
                {result.sensor_fault_likelihood}
              </span>
            </div>
          </div>

          {result.recommended_actions.length > 0 && (
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800">
              <div className="font-semibold text-[#334155] dark:text-[#CBD5E1] uppercase text-[10px] mb-1">
                Recommended Operator Actions
              </div>
              <ul className="space-y-1 text-slate-600 dark:text-slate-300">
                {result.recommended_actions.map((act, i) => (
                  <li key={i}>• {act}</li>
                ))}
              </ul>
            </div>
          )}

          {result.citations && result.citations.length > 0 && (
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-1">
              <div className="flex items-center gap-1 font-semibold text-[#334155] dark:text-[#CBD5E1] uppercase text-[10px]">
                <BookOpen className="w-3 h-3" /> Cited CMR 2017 / DGMS SOPs
              </div>
              {result.citations.map((c) => (
                <div key={c.id} className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                  <strong className="text-indigo-400">{c.id}</strong> ({c.source}): {c.title}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[#334155] dark:text-[#CBD5E1]">
          <MessageSquare className="w-3.5 h-3.5 text-indigo-500" />
          <span>Ask Mine Safety Copilot (Live Status & CMR 2017 / DGMS SOPs)</span>
        </div>
        <form onSubmit={(e) => void handleChat(e)} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={chatQuestion}
            onChange={(e) => setChatQuestion(e.target.value)}
            placeholder="e.g. What is the CMR 2017 methane withdrawal limit or current roof sag risk?"
            className="flex-1 min-w-[220px] px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
          />
          <button
            type="button"
            onClick={handleVoiceInput}
            title="Push-to-Talk Voice Query"
            className={`px-2.5 py-2 rounded-lg border text-xs font-semibold ${
              listening
                ? "border-rose-500 bg-rose-500/15 text-rose-500 animate-pulse"
                : "border-slate-300 dark:border-slate-700 text-[#334155] dark:text-[#CBD5E1] hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            {listening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
          </button>
          <button
            type="submit"
            disabled={chatLoading || !chatQuestion.trim()}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold"
          >
            <Send className="w-3.5 h-3.5" />
            {chatLoading ? "Asking..." : "Ask Copilot"}
          </button>
        </form>

        {chatReply && (
          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] text-[#334155] dark:text-[#CBD5E1]">{chatReply.context_summary}</span>
              <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-400 font-semibold text-[10px]">
                {chatReply.provider === "gemini" ? "Gemini AI" : "Local RAG"}
              </span>
            </div>
            <p className="text-slate-800 dark:text-slate-200 leading-relaxed">{chatReply.answer}</p>
            {chatReply.citations.length > 0 && (
              <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                Sources: {chatReply.citations.map((c) => `${c.id} (${c.source})`).join(" • ")}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
