/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#040916',
          900: '#071126',
          800: '#0d1b38',
          700: '#14274e',
          600: '#1e3a6d',
        },
        cyanaccent: '#22d3ee',
      },
    },
  },
  plugins: [],
}
