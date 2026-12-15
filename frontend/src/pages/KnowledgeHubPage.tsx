import React, { useEffect, useState } from "react";
import { BookOpen, ExternalLink, MessageSquare, Search } from "lucide-react";
import { api } from "../api/client";
import { AiAdvisorCard } from "../components/AiAdvisorCard";
import { ExplainabilityPanel } from "../components/ExplainabilityPanel";
import type { TelemetryPacket } from "../types";

export function KnowledgeHubPage({
  node1 = null,
  node2 = null,
}: {
  node1?: TelemetryPacket | null;
  node2?: TelemetryPacket | null;
}) {
  const [curated, setCurated] = useState<
    { id: string; category: string; title: string; summary: string; notes: string }[]
  >([]);
  const [links, setLinks] = useState<{ title: string; url: string; source: string }[]>([]);
  const [disclaimer, setDisclaimer] = useState("");
  const [topic, setTopic] = useState("Coal mining subsidence");
  const [wikiRes, setWikiRes] = useState<{
    found: boolean;
    title: string;
    summary: string;
    source_url: string;
    source: string;
    retrieved_at: string;
    disclaimer: string;
  } | null>(null);
  const [searching, setSearching] = useState(false);
  const [sopQuery, setSopQuery] = useState("What is the CMR 2017 CH4 methane withdrawal threshold?");
  const [sopReply, setSopReply] = useState<{
    answer: string;
    citations: { id: string; source: string; title: string; content: string }[];
    provider: string;
  } | null>(null);
  const [sopLoading, setSopLoading] = useState(false);

  const handleSopAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sopQuery.trim()) return;
    setSopLoading(true);
    try {
      setSopReply(await api.chatWithCopilot(sopQuery.trim(), "node_1"));
    } finally {
      setSopLoading(false);
    }
  };

  useEffect(() => {
    api
      .getKnowledgeDocs()
      .then((d) => {
        setCurated(d.curated);
        setLinks(d.external_links);
        setDisclaimer(d.disclaimer);
      })
      .catch(() => {});
  }, []);

  const handleWikiSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!topic.trim()) return;
    setSearching(true);
    try {
      setWikiRes(await api.searchWikipedia(topic.trim()));
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="space-y-4">
      <ExplainabilityPanel node1={node1} node2={node2} />
      <AiAdvisorCard />

      {/* Architecture Pipeline, Risk Levels & 4-Phase Roadmap */}
      <div className="royal-card p-5 space-y-5">
        <div>
          <h3 className="text-base font-bold">End-to-End Signal &amp; AI Pipeline Architecture</h3>
          <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
            Distributed underground ESP32 nodes communicate over 433 MHz LoRa SX1262 / RA-02 TDMA slots
            to the Raspberry Pi 5 edge gateway and Surface Monitoring Console.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="p-3.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 space-y-1">
            <div className="font-bold text-emerald-500">SAFE (Green Band)</div>
            <p className="text-slate-600 dark:text-slate-300">
              All active gas, structural strain, displacement, and vibration channels remain within
              calibrated baseline envelopes; single-frame noise spikes smoothed cleanly.
            </p>
          </div>
          <div className="p-3.5 rounded-lg border border-amber-500/40 bg-amber-500/10 space-y-1">
            <div className="font-bold text-amber-400">WARNING (Amber Band)</div>
            <p className="text-slate-600 dark:text-slate-300">
              Elevated gas concentration gradient, moderate roof strain drift, Page-Hinkley baseline
              shift, or pinned sensor fault detected; operator verification required.
            </p>
          </div>
          <div className="p-3.5 rounded-lg border border-rose-500/40 bg-rose-500/10 space-y-1">
            <div className="font-bold text-rose-500">CRITICAL (Crimson Band)</div>
            <p className="text-slate-600 dark:text-slate-300">
              Multi-domain hazard, cross-node correlation, rapid roof convergence velocity, or Smart
              Wearable SOS/fall detected — triggers audible siren, Gmail/Telegram alerts, and egress guidance.
            </p>
          </div>
        </div>

        <div>
          <h4 className="text-xs font-bold uppercase tracking-wider text-amber-400 mb-2">
            4-Phase Platform Scalability Roadmap
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            {[
              {
                phase: "Phase 1",
                title: "Multi-Node Real-Time Monitoring",
                desc: "Dual ESP32 structural/gas telemetry with explicit SENSOR_OFFLINE & CHECK PIN guards.",
              },
              {
                phase: "Phase 2",
                title: "Edge Intelligence & AI/ML",
                desc: "Hybrid Random Forest + Isolation Forest + Page-Hinkley + experimental Fukuzono 1/v indicators.",
              },
              {
                phase: "Phase 3",
                title: "LoRa Network & Scalability",
                desc: "433 MHz TDMA slot scheduling scaling seamlessly to Node N gallery repeaters.",
              },
              {
                phase: "Phase 4",
                title: "Smart Miner Safety Platform",
                desc: "Smart Helmet/Vest vitals (HR, SpO2, body temp, fall/SOS) + Gmail/Telegram alerts.",
              },
            ].map((item) => (
              <div key={item.phase} className="p-3 rounded-lg royal-surface-elevated space-y-1">
                <div className="text-[10px] font-mono font-bold uppercase text-violet-400">
                  {item.phase}
                </div>
                <div className="font-bold text-slate-900 dark:text-slate-100">{item.title}</div>
                <p className="text-[#334155] dark:text-[#CBD5E1]">{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="royal-card p-5 space-y-3">
        <div className="flex items-center gap-2">
          <BookOpen className="w-5 h-5 text-indigo-500" />
          <div>
            <h2 className="text-base font-bold">CORE CUTTERS Knowledge Hub & Reference Centre</h2>
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">{disclaimer}</p>
          </div>
        </div>

        <form onSubmit={handleWikiSearch} className="flex flex-wrap gap-2 pt-1">
          <input
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Search Wikipedia engineering topic (e.g. Methane, ESP32, Piezoelectricity)..."
            className="flex-1 min-w-[240px] px-3.5 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
          />
          <button
            type="submit"
            disabled={searching}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
          >
            <Search className="w-3.5 h-3.5" />
            {searching ? "Searching..." : "Search Wikipedia API"}
          </button>
        </form>

        {wikiRes && (
          <div className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#1E293B]/60 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-bold text-sm">{wikiRes.title}</span>
              <span className="text-[#334155] dark:text-[#CBD5E1]">
                {wikiRes.source} • {new Date(wikiRes.retrieved_at).toLocaleString()}
              </span>
            </div>
            <p className="text-slate-700 dark:text-slate-300 leading-relaxed">{wikiRes.summary}</p>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="text-[11px] text-amber-500">{wikiRes.disclaimer}</span>
              {wikiRes.source_url && (
                <a
                  href={wikiRes.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-indigo-500 hover:underline font-semibold"
                >
                  Open Source Article <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-3">
        <div className="flex items-center gap-2">
          <MessageSquare className="w-5 h-5 text-emerald-500" />
          <div>
            <h3 className="text-sm font-bold">CMR 2017 / DGMS Safety Copilot (Local RAG)</h3>
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
              Query statutory coal mine regulations, gas TLVs, strata control rules & live telemetry status
            </p>
          </div>
        </div>
        <form onSubmit={handleSopAsk} className="flex flex-wrap gap-2">
          <input
            value={sopQuery}
            onChange={(e) => setSopQuery(e.target.value)}
            className="flex-1 min-w-[240px] px-3.5 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
          />
          <button
            type="submit"
            disabled={sopLoading}
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold"
          >
            {sopLoading ? "Querying SOPs..." : "Query Safety SOPs"}
          </button>
        </form>
        {sopReply && (
          <div className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#1E293B]/60 space-y-2 text-xs">
            <p className="text-slate-700 dark:text-slate-200 leading-relaxed">{sopReply.answer}</p>
            {sopReply.citations.map((c) => (
              <div key={c.id} className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                <strong className="text-indigo-500">{c.id}</strong> ({c.source}): {c.content}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {curated.map((doc) => (
          <div
            key={doc.id}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-2"
          >
            <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase bg-indigo-500/15 text-indigo-500">
              {doc.category}
            </span>
            <h3 className="text-sm font-bold">{doc.title}</h3>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{doc.summary}</p>
            <p className="text-[11px] text-amber-500">{doc.notes}</p>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
        <h3 className="text-sm font-bold mb-3">Official Technical Documentation Links ({links.length})</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {links.map((l) => (
            <a
              key={l.url}
              href={l.url}
              target="_blank"
              rel="noreferrer"
              className="flex items-center justify-between p-3 rounded-lg border border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50 text-xs"
            >
              <div>
                <div className="font-semibold">{l.title}</div>
                <div className="text-[#334155] dark:text-[#CBD5E1]">{l.source}</div>
              </div>
              <ExternalLink className="w-4 h-4 text-indigo-500 shrink-0" />
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}
