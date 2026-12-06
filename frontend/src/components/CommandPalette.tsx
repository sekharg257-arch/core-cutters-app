import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Command,
  Download,
  HelpCircle,
  Maximize2,
  Search,
  Settings,
  ShieldCheck,
  SunMoon,
} from "lucide-react";
import type { NavTab } from "./Layout";
import type { RoleType } from "../types";

export interface PaletteAction {
  id: string;
  group: "Navigation" | "Exports & Tools";
  label: string;
  hint: string;
  icon: React.ReactNode;
  run: () => void | Promise<void>;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  role: RoleType;
  onTabChange: (tab: NavTab) => void;
  onToggleFocusMode: () => void;
  onToggleTheme: () => void;
  onOpenGuide: () => void;
  onExportCsv?: () => Promise<void>;
  onExportJson?: () => Promise<void>;
  onExportPdf?: () => Promise<void>;
}

export function CommandPalette({
  open,
  onClose,
  role,
  onTabChange,
  onToggleFocusMode,
  onToggleTheme,
  onOpenGuide,
  onExportCsv,
  onExportJson,
  onExportPdf,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const actions = useMemo<PaletteAction[]>(() => {
    const canOperate = role === "admin" || role === "operator";
    const list: PaletteAction[] = [
      {
        id: "nav-overview",
        group: "Navigation",
        label: "Go to Live Overview",
        hint: "Telemetry & Map",
        icon: <Activity className="w-4 h-4 text-amber-400" />,
        run: () => onTabChange("overview"),
      },
      {
        id: "nav-analytics",
        group: "Navigation",
        label: "Go to Telemetry Analytics",
        hint: "Charts & History",
        icon: <BarChart3 className="w-4 h-4 text-violet-400" />,
        run: () => onTabChange("analytics"),
      },
      {
        id: "nav-knowledge",
        group: "Navigation",
        label: "Go to AI & ML Knowledge Hub",
        hint: "Benchmarks & SOPs",
        icon: <BookOpen className="w-4 h-4 text-emerald-400" />,
        run: () => onTabChange("knowledge"),
      },
    ];
    if (canOperate) {
      list.push(
        {
          id: "nav-alerts",
          group: "Navigation",
          label: "Go to Alerts & Gmail Dispatch",
          hint: "Acknowledge & Email",
          icon: <Bell className="w-4 h-4 text-rose-400" />,
          run: () => onTabChange("alerts"),
        },
        {
          id: "nav-settings",
          group: "Navigation",
          label: "Go to Hardware & Nodes",
          hint: "Weather, Gmail & Keys",
          icon: <Settings className="w-4 h-4 text-amber-400" />,
          run: () => onTabChange("settings"),
        }
      );
    }
    if (role === "admin") {
      list.push({
        id: "nav-admin",
        group: "Navigation",
        label: "Go to Administration Console",
        hint: "Security & Audit Chain",
        icon: <ShieldCheck className="w-4 h-4 text-emerald-400" />,
        run: () => onTabChange("admin"),
      });
    }
    list.push(
      {
        id: "tool-focus",
        group: "Exports & Tools",
        label: "Toggle Focus Mode",
        hint: "Enlarge primary KPIs",
        icon: <Maximize2 className="w-4 h-4 text-violet-300" />,
        run: onToggleFocusMode,
      },
      {
        id: "tool-guide",
        group: "Exports & Tools",
        label: "Open ? Quick Diagnostics Guide",
        hint: "Safety & pin check help",
        icon: <HelpCircle className="w-4 h-4 text-amber-400" />,
        run: onOpenGuide,
      },
      {
        id: "tool-theme",
        group: "Exports & Tools",
        label: "Toggle Royal Dark / Sunlit Ivory Theme",
        hint: "Switch UI theme",
        icon: <SunMoon className="w-4 h-4 text-amber-400" />,
        run: onToggleTheme,
      }
    );
    if (onExportCsv) {
      list.push({
        id: "exp-csv",
        group: "Exports & Tools",
        label: "Export Telemetry CSV",
        hint: "Offline audit log",
        icon: <Download className="w-4 h-4 text-emerald-400" />,
        run: onExportCsv,
      });
    }
    if (onExportJson) {
      list.push({
        id: "exp-json",
        group: "Exports & Tools",
        label: "Export Telemetry JSON",
        hint: "Structured archive",
        icon: <Download className="w-4 h-4 text-violet-300" />,
        run: onExportJson,
      });
    }
    if (onExportPdf) {
      list.push({
        id: "exp-pdf",
        group: "Exports & Tools",
        label: "Download Shift Report (PDF)",
        hint: "Compliance summary",
        icon: <Download className="w-4 h-4 text-rose-400" />,
        run: onExportPdf,
      });
    }
    return list;
  }, [
    role,
    onTabChange,
    onToggleFocusMode,
    onOpenGuide,
    onToggleTheme,
    onExportCsv,
    onExportJson,
    onExportPdf,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.hint.toLowerCase().includes(q) ||
        a.group.toLowerCase().includes(q)
    );
  }, [actions, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIdx(0);
      window.setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  if (!open) return null;

  const execute = (item: PaletteAction) => {
    onClose();
    void item.run();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Operator Command Palette"
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-black/70 backdrop-blur-sm animate-panel-enter"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-2xl border border-amber-500/40 bg-[#0F172A]/95 text-slate-100 shadow-2xl shadow-violet-950/60 overflow-hidden animate-modal-enter"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-slate-800">
          <Search className="w-4 h-4 text-amber-400 shrink-0" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIdx(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIdx((i) => (filtered.length ? (i + 1) % filtered.length : 0));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIdx((i) =>
                  filtered.length ? (i - 1 + filtered.length) % filtered.length : 0
                );
              } else if (e.key === "Enter" && filtered[activeIdx]) {
                e.preventDefault();
                execute(filtered[activeIdx]);
              } else if (e.key === "Escape") {
                e.preventDefault();
                onClose();
              }
            }}
            placeholder="Type a command, tab, or export..."
            className="w-full bg-transparent text-sm text-slate-100 placeholder-slate-400 focus:outline-none"
          />
          <kbd className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-mono text-slate-400">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
          {filtered.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-400">
              No matching operator commands.
            </div>
          ) : (
            filtered.map((item, idx) => {
              const selected = idx === activeIdx;
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIdx(idx)}
                  onClick={() => execute(item)}
                  className={`w-full flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-left text-xs transition-colors duration-150 ${
                    selected
                      ? "bg-gradient-to-r from-violet-600/35 to-amber-500/20 border border-amber-400/40 text-white"
                      : "border border-transparent text-slate-300 hover:bg-[#1E293B]/60"
                  }`}
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    {item.icon}
                    <span className="font-semibold truncate">{item.label}</span>
                  </span>
                  <span className="text-[10px] font-mono text-slate-400 shrink-0">
                    {item.group} · {item.hint}
                  </span>
                </button>
              );
            })
          )}
        </div>

        <div className="px-4 py-2 border-t border-slate-800 bg-[#070B19]/70 flex items-center justify-between text-[10px] text-slate-400 font-mono">
          <span className="inline-flex items-center gap-1">
            <Command className="w-3 h-3 text-amber-400" /> Ctrl+K Quick Palette
          </span>
          <span>↑↓ Navigate • Enter Run</span>
        </div>
      </div>
    </div>
  );
}
