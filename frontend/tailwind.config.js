/** @type {import('tailwindcss').Config} */
import palette from "tailwindcss/colors";

const tones = ["slate", "blue", "rose", "red", "emerald", "amber", "orange", "indigo", "green", "cyan"];
const adaptive = Object.fromEntries(tones.map(tone => [tone, Object.fromEntries(
  Object.keys(palette[tone]).map(level => [level, "var(--" + tone + "-" + level + ")"])
)]));

export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ...adaptive,
        canvas: "var(--canvas)",
        ink: "var(--ink)",
        muted: "#6b7280",
        brand: "var(--accent)",
        sidebar: "#0c192e",
      },
      boxShadow: {
        card: "0 2px 12px rgba(15, 23, 42, 0.045)",
      },
    },
  },
  plugins: [({addBase}) => {
    const light = {}, dark = {};
    for (const tone of tones) {
      for (const [level, hex] of Object.entries(palette[tone])) {
        const name = "--" + tone + "-" + level;
        light[name] = hex;
        const scale = tone === "slate"
          ? {50:900,100:800,200:700,300:600,400:400,500:300,600:300,700:200,800:100,900:50}
          : {50:950,100:900,200:800,300:700,600:400,700:300,800:200,900:100};
        dark[name] = palette[tone][scale[level]] || hex;
      }
    }
    addBase({":root": light, '[data-theme="dark"]': dark});
  }],
};
