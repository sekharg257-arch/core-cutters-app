import React, { useEffect, useRef, useState } from "react";

interface HoldConfirmButtonProps {
  onConfirm: () => void | Promise<void>;
  label: string;
  holdLabel?: string;
  holdDurationMs?: number;
  disabled?: boolean;
  className?: string;
  icon?: React.ReactNode;
}

/**
 * Poka-Yoke 1.5s Press-and-Hold safety confirmation button with circular Gold progress ring.
 */
export function HoldConfirmButton({
  onConfirm,
  label,
  holdLabel = "Keep holding...",
  holdDurationMs = 1500,
  disabled = false,
  className = "",
  icon,
}: HoldConfirmButtonProps) {
  const [holding, setHolding] = useState(false);
  const [progress, setProgress] = useState(0);
  const rafRef = useRef<number | null>(null);
  const startRef = useRef<number>(0);
  const firedRef = useRef<boolean>(false);

  const stopHold = () => {
    setHolding(false);
    setProgress(0);
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  };

  useEffect(() => stopHold, []);

  const startHold = () => {
    if (disabled || holding) return;
    firedRef.current = false;
    setHolding(true);
    startRef.current = performance.now();

    const tick = (now: number) => {
      const pct = Math.min(1, (now - startRef.current) / holdDurationMs);
      setProgress(pct);
      if (pct >= 1 && !firedRef.current) {
        firedRef.current = true;
        stopHold();
        void onConfirm();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const radius = 6.5;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - progress);

  return (
    <button
      type="button"
      disabled={disabled}
      onPointerDown={startHold}
      onPointerUp={stopHold}
      onPointerLeave={stopHold}
      onPointerCancel={stopHold}
      onKeyDown={(e) => {
        if ((e.key === " " || e.key === "Enter") && !e.repeat) {
          e.preventDefault();
          startHold();
        }
      }}
      onKeyUp={(e) => {
        if (e.key === " " || e.key === "Enter") {
          stopHold();
        }
      }}
      title="Press and hold for 1.5 seconds to confirm"
      className={`relative overflow-hidden select-none inline-flex items-center gap-1.5 transition-transform active:scale-[0.98] disabled:opacity-50 ${className}`}
    >
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-0 bg-amber-400/25 pointer-events-none transition-none"
        style={{ width: `${Math.round(progress * 100)}%` }}
      />
      <span className="relative z-10 inline-flex items-center gap-1.5">
        {holding ? (
          <svg className="w-3.5 h-3.5 -rotate-90 shrink-0" viewBox="0 0 18 18">
            <circle
              cx="9"
              cy="9"
              r={radius}
              fill="none"
              stroke="currentColor"
              strokeOpacity="0.25"
              strokeWidth="2.2"
            />
            <circle
              cx="9"
              cy="9"
              r={radius}
              fill="none"
              stroke="#FBBF24"
              strokeWidth="2.2"
              strokeDasharray={circumference}
              strokeDashoffset={dashOffset}
              strokeLinecap="round"
            />
          </svg>
        ) : (
          icon
        )}
        <span>{holding ? holdLabel : label}</span>
      </span>
    </button>
  );
}
