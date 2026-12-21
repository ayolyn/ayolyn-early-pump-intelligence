/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        terminal: {
          bg: '#090b0f',
          panel: '#10141c',
          border: '#1f2633',
          muted: '#8b95a7',
        },
      },
    },
  },
  plugins: [],
};
