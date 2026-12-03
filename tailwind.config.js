/** Tailwind is compiled once into app/static/css/app.css (committed). Rebuild with: npm run build:css */
module.exports = {
  content: ["./app/templates/**/*.html", "./app/static/js/**/*.js"],
  theme: {
    extend: {
      colors: {
        brand: {
          yellow: "#FFD928",
          red: "#D71920",
          darkred: "#B5121B",
          grey: "#F7F7F7",
          ink: "#222222",
        },
      },
    },
  },
  plugins: [],
};
