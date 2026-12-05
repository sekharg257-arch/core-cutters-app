import React from "react";

/**
 * Custom CORE CUTTERS Royal Shield emblem with subtle Imperial Gold + Amethyst aura.
 */
export function RoyalShieldEmblem({ size = "md" }: { size?: "sm" | "md" | "lg" }) {
  const dim =
    size === "lg" ? "w-12 h-12" : size === "sm" ? "w-8 h-8" : "w-9 h-9";
  const svgDim = size === "lg" ? 26 : size === "sm" ? 18 : 20;
  return (
    <div
      className={`${dim} rounded-xl bg-gradient-to-br from-violet-600 via-purple-700 to-amber-500 p-[1.5px] animate-shield-aura shrink-0`}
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
            fill="rgba(139, 92, 246, 0.22)"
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
    <div className="royal-card p-8 text-center flex flex-col items-center justify-center space-y-3 animate-panel-enter">
      <svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
        <circle cx="32" cy="32" r="27" stroke="rgba(139, 92, 246, 0.35)" strokeWidth="2" strokeDasharray="5 4" />
        <circle cx="32" cy="32" r="18" fill="rgba(245, 158, 11, 0.10)" stroke="#F59E0B" strokeWidth="1.5" />
        <path
          d="M20 33H26L29.5 24L34.5 40L38.5 30.5L41 33H45"
          stroke="#C4B5FD"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <div className="text-sm font-bold text-slate-800 dark:text-slate-100">{title}</div>
      <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md">{subtitle}</p>
      {action}
    </div>
  );
}
