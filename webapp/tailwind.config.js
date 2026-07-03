/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./templates/**/*.html'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Segoe UI', 'Noto Sans Lao', 'Sarabun', 'system-ui', 'sans-serif'],
      },
      colors: {
        ink: {
          900: '#0b1020',
          800: '#131a35',
        },
      },
    },
  },
  plugins: [],
};
