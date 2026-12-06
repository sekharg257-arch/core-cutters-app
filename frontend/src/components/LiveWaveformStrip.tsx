import { useEffect, useRef, useState } from "react";
import { Activity, Pause, Play } from "lucide-react";
import type { TelemetryPacket } from "../types";
import { PulseBeacon } from "./RoyalPrimitives";

export function LiveWaveformStrip({
  node1,
  node2,
}: {
  node1: TelemetryPacket | null;
  node2: TelemetryPacket | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [paused, setPaused] = useState(false);
  const pausedRef = useRef(false);
  const latestRef = useRef({
    mq4: 620,
    piezo: 140,
    mq2n2: 560,
    critical: false,
  });

  useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  useEffect(() => {
    latestRef.current = {
      mq4: typeof node1?.readings.mq4_adc === "number" ? node1.readings.mq4_adc : 620,
      piezo: typeof node1?.readings.piezo_adc === "number" ? node1.readings.piezo_adc : 140,
      mq2n2: typeof node2?.readings.mq2_adc === "number" ? node2.readings.mq2_adc : 560,
      critical:
        node1?.risk_level === "CRITICAL" || node2?.risk_level === "CRITICAL",
    };
  }, [node1, node2]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduceMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    let rafId = 0;
    let phase = 0;

    const renderFrame = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(280, Math.floor(rect.width));
      const h = 68;
      if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
        canvas.width = w * dpr;
        canvas.height = h * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Midnight Sapphire backdrop
      ctx.fillStyle = "#070B19";
      ctx.fillRect(0, 0, w, h);

      // Subtle horizontal reference grid
      ctx.strokeStyle = "rgba(139, 92, 246, 0.16)";
      ctx.lineWidth = 1;
      for (const y of [17, 34, 51]) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
      }

      const { mq4, piezo, mq2n2, critical } = latestRef.current;
      const mq4Norm = Math.min(1, Math.max(0.12, mq4 / 3600));
      const piezoNorm = Math.min(1, Math.max(0.1, piezo / 3000));
      const mq2Norm = Math.min(1, Math.max(0.1, mq2n2 / 3600));

      const drawTrace = (amp: number, freq: number, shift: number, color: string) => {
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.85;
        ctx.beginPath();
        for (let x = 0; x <= w; x += 3) {
          const normX = x / Math.max(1, w);
          const env = 0.65 + 0.35 * Math.sin(normX * Math.PI);
          const y =
            h / 2 +
            Math.sin(x * freq + phase + shift) * (amp * 21 * env) +
            Math.cos(x * freq * 2.3 - phase * 1.4) * (amp * 6);
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      };

      drawTrace(mq4Norm, 0.032, 0.0, critical ? "#F43F5E" : "#FBBF24"); // Imperial Gold / Crimson
      drawTrace(piezoNorm, 0.055, 1.4, "#C4B5FD"); // Royal Amethyst Soft
      drawTrace(mq2Norm, 0.025, 2.7, "#10B981"); // Emerald

      if (!reduceMotion && !pausedRef.current) {
        phase += critical ? 0.115 : 0.06;
      }
      if (!reduceMotion) {
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    renderFrame();
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, []);

  const isCritical = node1?.risk_level === "CRITICAL" || node2?.risk_level === "CRITICAL";

  return (
    <div className="royal-card royal-glass-sweep p-3.5 animate-card-reveal">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-xs">
        <div className="flex items-center gap-2 font-semibold">
          <Activity className="w-4 h-4 text-amber-400" />
          <span>Live Multi-Channel Telemetry Oscilloscope</span>
          <span
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono border ${
              paused
                ? "border-slate-600 bg-slate-800/70 text-slate-300"
                : isCritical
                  ? "border-rose-500/40 bg-rose-500/15 text-rose-400"
                  : "border-emerald-500/35 bg-emerald-500/10 text-emerald-400"
            }`}
          >
            {!paused && <PulseBeacon tone={isCritical ? "crimson" : "emerald"} />}
            {paused ? "PAUSED" : "60 FPS LIVE"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-[#334155] dark:text-[#CBD5E1] tabular-nums">
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-amber-400" />
            N1 MQ-4: {typeof node1?.readings.mq4_adc === "number" ? `${node1.readings.mq4_adc.toFixed(0)} ADC` : "—"}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-violet-300" />
            N1 Piezo: {typeof node1?.readings.piezo_adc === "number" ? `${node1.readings.piezo_adc.toFixed(0)} ADC` : "—"}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-emerald-500" />
            N2 MQ-2: {typeof node2?.readings.mq2_adc === "number" ? `${node2.readings.mq2_adc.toFixed(0)} ADC` : "—"}
          </span>
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="royal-btn inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-300 dark:border-slate-700 text-[10px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
          >
            {paused ? <Play className="w-3 h-3 text-emerald-400" /> : <Pause className="w-3 h-3 text-amber-400" />}
            {paused ? "Resume Wave" : "Freeze Wave"}
          </button>
        </div>
      </div>
      <canvas ref={canvasRef} className="w-full h-[68px] rounded-lg border border-slate-800 block" />
    </div>
  );
}
