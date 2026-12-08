/** @type {import('tailwindcss').Config} */
// Warm & friendly light theme. The pages were written for a dark theme using
// "white with transparency" for raised surfaces and the slate scale for text.
// Here white becomes the warm ink and slate is reversed (100 = darkest text),
// so every page turns light with soft warm tints, without rewriting each page.
const ink = "#1c1917";
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        white: ink,
        slate: {
          50: "#0c0a09", 100: "#1c1917", 200: "#292524", 300: "#44403c", 400: "#57534e", 500: "#78716c",
          600: "#a8a29e", 700: "#d6d3d1", 800: "#e7e5e4", 900: "#f5f5f4", 950: "#fafaf9",
        },
        paper: "#fffbf5",
        panel: "#ffffff",
        panel2: "#fff7ed",
        line: "#efe3d3",
        neon: "#ea580c",
        good: "#15803d",
        bad: "#dc2626",
        danger: "#dc2626",
        warn: "#b45309"
      },
      borderRadius: {
        card: "18px"
      },
      boxShadow: {
        float: "0 18px 40px rgba(120, 72, 30, 0.12)",
        soft: "0 1px 2px rgba(120, 72, 30, 0.06), 0 4px 14px rgba(120, 72, 30, 0.06)"
      }
    }
  },
  plugins: []
};
