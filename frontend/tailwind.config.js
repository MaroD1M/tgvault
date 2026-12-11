/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{vue,ts}"],
  theme: {
    extend: {
      colors: {
        bg: "#0e1621",
        panel: "#17212b",
        panel2: "#1f2b38",
        accent: "#2aabee",
        muted: "#8a9aa8",
      },
    },
  },
  plugins: [],
};
