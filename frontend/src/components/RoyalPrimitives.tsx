import React, { useEffect, useRef, useState } from "react";

/**
 * Custom CORE CUTTERS Royal Shield emblem with floating ambient motion and gold aura.
 */
export function RoyalShieldEmblem({
  size = "md",
  floating = false,
}: {
  size?: "sm" | "md" | "lg";
  floating?: boolean;
}) {
  const dim =
    size === "lg" ? "w-14 h-14" : size === "sm" ? "w-8 h-8" : "w-9 h-9";
  const svgDim = size === "lg" ? 28 : size === "sm" ? 18 : 20;
  return (
    <div
      className={`${dim} rounded-xl bg-gradient-to-br from-violet-600 via-purple-700 to-amber-500 p-[1.5px] animate-shield-aura shrink-0 ${
        floating ? "animate-ambient-float" : ""
      }`}
    >
      <div className="w-full h-full rounded-[10px] bg-[#070B19] flex items-center justify-center">
        <svg
          width={svgDim}
          height={svgDim}
          viewBox="0 0 24 24"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M12 2.5L4.5 5.6V11.8C4.5 16.7 7.7 20.9 12 22.3C16.3 20.9 19.5 16.7 19.5 11.8V5.6L12 2.5Z"
            stroke="#FBBF24"
            strokeWidth="1.75"
            fill="rgba(139, 92, 246, 0.24)"
          />
          <path
            d="M7.8 12.5H10L11.2 9.4L13 15.1L14.4 11.6L15.4 12.5H16.6"
            stroke="#FBBF24"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </div>
  );
}

/**
 * Expanding live status beacon ring (Emerald / Amber / Crimson).
 */
export function PulseBeacon({
  tone = "emerald",
}: {
  tone?: "emerald" | "amber" | "crimson" | "violet";
}) {
  const colors =
    tone === "crimson"
      ? { ring: "bg-rose-500", dot: "bg-rose-500" }
      : tone === "amber"
        ? { ring: "bg-amber-400", dot: "bg-amber-400" }
        : tone === "violet"
          ? { ring: "bg-violet-400", dot: "bg-violet-400" }
          : { ring: "bg-emerald-400", dot: "bg-emerald-500" };

  return (
    <span className="relative flex h-2.5 w-2.5 shrink-0" aria-hidden="true">
      <span
        className={`animate-pulse-ring absolute inline-flex h-full w-full rounded-full opacity-75 ${colors.ring}`}
      />
      <span className={`relative inline-flex rounded-full h-2.5 w-2.5 ${colors.dot}`} />
    </span>
  );
}

/**
 * GPU-accelerated IntersectionObserver scroll reveal wrapper (zero layout shift).
 */
export function ScrollReveal({
  children,
  delayMs = 0,
  className = "",
}: {
  children: React.ReactNode;
  delayMs?: number;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setVisible(true);
            observer.disconnect();
            break;
          }
        }
      },
      { threshold: 0.08, rootMargin: "0px 0px -24px 0px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      style={{ transitionDelay: `${delayMs}ms` }}
      className={`transition-all duration-500 ease-out will-change-transform ${
        visible ? "opacity-100 translate-y-0 scale-100" : "opacity-0 translate-y-3 scale-[0.99]"
      } ${className}`}
    >
      {children}
    </div>
  );
}

/**
 * Shimmer skeleton placeholder using Royal Navy & Imperial Gold gradients.
 */
export function RoyalSkeletonCard({ rows = 2, className = "" }: { rows?: number; className?: string }) {
  return (
    <div className={`royal-card p-4 space-y-2.5 ${className}`} aria-busy="true">
      <div className="h-3.5 w-1/3 rounded royal-skeleton" />
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className={`h-6 rounded royal-skeleton ${i % 2 === 0 ? "w-5/6" : "w-2/3"}`}
        />
      ))}
    </div>
  );
}

/**
 * Custom Royal vector status graphic for empty/waiting states.
 */
export function RoyalEmptyState({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="royal-card p-8 text-center flex flex-col items-center justify-center space-y-3 animate-card-reveal">
      <svg
        width="58"
        height="58"
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
        className="animate-ambient-float"
      >
        <circle cx="32" cy="32" r="27" stroke="rgba(139, 92, 246, 0.35)" strokeWidth="2" strokeDasharray="5 4" />
        <circle cx="32" cy="32" r="18" fill="rgba(245, 158, 11, 0.12)" stroke="#F59E0B" strokeWidth="1.5" />
        <path
          d="M20 33H26L29.5 24L34.5 40L38.5 30.5L41 33H45"
          stroke="#C4B5FD"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <div className="text-sm font-bold text-slate-800 dark:text-slate-100">{title}</div>
      <p className="text-xs text-[#334155] dark:text-[#E2E8F0] max-w-md">{subtitle}</p>
      {action}
    </div>
  );
}
