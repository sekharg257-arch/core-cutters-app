/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        royal: {
          canvas: "#060A14",
          surface: "#0F172A",
          elevated: "#162033",
          gold: "#F59E0B",
          goldBright: "#FBBF24",
          amethyst: "#8B5CF6",
          amethystSoft: "#C4B5FD",
          emerald: "#10B981",
          crimson: "#F43F5E",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      keyframes: {
        ambientFloat: {
          "0%, 100%": { transform: "translate3d(0, 0px, 0)" },
          "50%": { transform: "translate3d(0, -7px, 0)" },
        },
        beaconWave: {
          "0%": { transform: "scale(0.85)", opacity: "0.8" },
          "80%, 100%": { transform: "scale(2.35)", opacity: "0" },
        },
        cardReveal: {
          from: { opacity: "0", transform: "translate3d(0, 14px, 0) scale(0.985)" },
          to: { opacity: "1", transform: "translate3d(0, 0, 0) scale(1)" },
        },
        dashFlow: {
          to: { strokeDashoffset: "-28" },
        },
      },
      animation: {
        "ambient-float": "ambientFloat 4.8s ease-in-out infinite",
        "beacon-wave": "beaconWave 1.9s cubic-bezier(0, 0, 0.2, 1) infinite",
        "card-reveal": "cardReveal 380ms cubic-bezier(0.16, 1, 0.3, 1) both",
        "dash-flow": "dashFlow 1.4s linear infinite",
      },
    },
  },
  plugins: [],
};
