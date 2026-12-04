/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        nv: {
          bg: "#030712",
          panel: "rgba(9, 14, 28, 0.82)",
          cyan: "#00f0ff",
          blue: "#3b82f6",
          purple: "#a855f7",
        },
      },
    },
  },
  plugins: [],
};
