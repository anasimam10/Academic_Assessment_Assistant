import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#FAF9F6",
        surface: "#FFFFFF",
        sidebar: "#F4F2EC",
        border: "#E5E0D8",
        charcoal: "#1F2421",
        muted: "#5C615E",
        accent: {
          DEFAULT: "#2F5D50",
          hover: "#244A3F",
          soft: "#EBF1EE",
        },
        terracotta: {
          DEFAULT: "#A65D43",
          soft: "#F6ECE8",
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        serif: ["var(--font-source-serif)", "Georgia", "serif"],
      },
    },
  },
  plugins: [],
};

export default config;
