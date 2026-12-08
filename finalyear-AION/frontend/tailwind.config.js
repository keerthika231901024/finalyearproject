/** @type {import('tailwindcss').Config} */
// Midnight & lime theme: near-black sidebar, dark blue-grey pages, lime accent.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#111827",
        panel: "#1a2233",
        panel2: "#222c40",
        line: "#263043",
        neon: "#a3e635",
        good: "#4ade80",
        bad: "#f87171",
        danger: "#ef4444",
        warn: "#fbbf24"
      },
      borderRadius: {
        card: "18px"
      },
      boxShadow: {
        float: "0 18px 40px rgba(0, 0, 0, 0.45)",
        soft: "0 1px 2px rgba(0, 0, 0, 0.3), 0 4px 14px rgba(0, 0, 0, 0.2)"
      }
    }
  },
  plugins: []
};
