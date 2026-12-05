/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        royal: {
          canvas: "#070B19",
          surface: "#0F172A",
          elevated: "#1E293B",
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
    },
  },
  plugins: [],
};
