import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          DEFAULT: "#171410",
          light: "#2E2822",
          dark: "#0A0806",
        },
        stone: {
          DEFAULT: "#EDE6D6",
          warm: "#E8E0CE",
          dark: "#D6CEBB",
        },
        linen: {
          DEFAULT: "#F8F5EC",
          dark: "#EFEADE",
        },
        brass: {
          DEFAULT: "#A47C2B",
          light: "#C4A04A",
          dark: "#7A5A1E",
          pale: "#D4BF80",
        },
        verde: {
          DEFAULT: "#284C3E",
          light: "#3A6B58",
          dark: "#1A3329",
          mist: "#E2EDE7",
        },
        clay: {
          DEFAULT: "#95392B",
          light: "#B54A3A",
          dark: "#75291E",
          mist: "#F5E4E0",
        },
      },
      fontFamily: {
        display: ["var(--font-fraunces)", "Georgia", "serif"],
        sans: ["var(--font-public-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-ibm-plex-mono)", "Menlo", "monospace"],
      },
      fontSize: {
        "2xs": ["0.625rem", { lineHeight: "0.875rem" }],
      },
      borderRadius: {
        "seal": "1.25rem",
        "seal-sm": "0.875rem",
        "seal-lg": "1.75rem",
        "seal-full": "9999px",
      },
      boxShadow: {
        "warm": "0 2px 20px -4px rgba(23, 20, 16, 0.08), 0 4px 8px -4px rgba(23, 20, 16, 0.04)",
        "card": "0 1px 3px rgba(23, 20, 16, 0.04), 0 1px 2px rgba(23, 20, 16, 0.06)",
        "elevated": "0 12px 48px -12px rgba(23, 20, 16, 0.10), 0 4px 12px -4px rgba(23, 20, 16, 0.04)",
        "seal": "0 4px 24px -6px rgba(164, 124, 43, 0.15), 0 2px 6px -2px rgba(164, 124, 43, 0.05)",
        "button": "0 4px 14px -2px rgba(164, 124, 43, 0.20)",
        "ink": "0 4px 14px -2px rgba(23, 20, 16, 0.12)",
      },
      animation: {
        "reveal": "reveal 0.6s cubic-bezier(0.22, 1, 0.36, 1) forwards",
        "rise": "rise 0.5s cubic-bezier(0.22, 1, 0.36, 1) forwards",
        "fade-in": "fadeIn 0.5s ease-out forwards",
        "stamp": "stamp 0.3s cubic-bezier(0.34, 1.56, 0.64, 1) forwards",
        "shimmer": "shimmer 2.5s ease-in-out infinite",
        "pulse-soft": "pulseSoft 3s ease-in-out infinite",
      },
      keyframes: {
        reveal: {
          "0%": { opacity: "0", transform: "translateY(16px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        rise: {
          "0%": { opacity: "0", transform: "translateY(8px) scale(0.98)" },
          "100%": { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        fadeIn: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        stamp: {
          "0%": { transform: "scale(0.8)", opacity: "0" },
          "60%": { transform: "scale(1.05)", opacity: "1" },
          "100%": { transform: "scale(1)", opacity: "1" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
        pulseSoft: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.7" },
        },
      },
      backgroundImage: {
        "seal-gradient": "linear-gradient(135deg, #A47C2B 0%, #C4A04A 50%, #A47C2B 100%)",
        "wax-pattern": "radial-gradient(circle at 50% 50%, rgba(164,124,43,0.03) 0%, transparent 70%)",
      },
    },
  },
  plugins: [],
};

export default config;
