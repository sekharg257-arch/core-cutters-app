import { useEffect, useRef } from "react";
import { Activity } from "lucide-react";
import type { TelemetryPacket } from "../types";

export function LiveWaveformStrip({
  node1,
  node2,
}: {
  node1: TelemetryPacket | null;
  node2: TelemetryPacket | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const latestRef = useRef({
    mq4: 620,
    piezo: 140,
    mq2n2: 560,
    critical: false,
  });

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
      const h = 64;
      if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
        canvas.width = w * dpr;
        canvas.height = h * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Midnight Sapphire backdrop
      ctx.fillStyle = "#070B19";
      ctx.fillRect(0, 0, w, h);

      // Subtle horizontal reference grid
      ctx.strokeStyle = "rgba(139, 92, 246, 0.14)";
      ctx.lineWidth = 1;
      for (const y of [16, 32, 48]) {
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
        ctx.lineWidth = 1.75;
        ctx.beginPath();
        for (let x = 0; x <= w; x += 3) {
          const normX = x / Math.max(1, w);
          const env = 0.65 + 0.35 * Math.sin(normX * Math.PI);
          const y =
            h / 2 +
            Math.sin(x * freq + phase + shift) * (amp * 20 * env) +
            Math.cos(x * freq * 2.3 - phase * 1.4) * (amp * 6);
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      };

      drawTrace(mq4Norm, 0.032, 0.0, critical ? "#F43F5E" : "#FBBF24"); // Imperial Gold / Crimson
      drawTrace(piezoNorm, 0.055, 1.4, "#C4B5FD"); // Royal Amethyst Soft
      drawTrace(mq2Norm, 0.025, 2.7, "#10B981"); // Emerald

      if (!reduceMotion) {
        phase += critical ? 0.11 : 0.055;
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    renderFrame();
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, []);

  return (
    <div className="royal-card p-3.5 animate-panel-enter">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-xs">
        <div className="flex items-center gap-2 font-semibold">
          <Activity className="w-4 h-4 text-royal-goldBright" />
          <span>Live Multi-Channel Telemetry Oscilloscope (Canvas rAF)</span>
        </div>
        <div className="flex items-center gap-3 font-mono text-[11px] text-slate-400 tabular-nums">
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
        </div>
      </div>
      <canvas ref={canvasRef} className="w-full h-16 rounded-lg border border-slate-800 block" />
    </div>
  );
}
