/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{svelte,js,ts,jsx,tsx}",
  ],
  darkMode: 'class', // Support dark mode swapping
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#f5f3ff',
          100: '#eedeff',
          200: '#ddd6fe',
          300: '#c4b5fd',
          400: '#a78bfa',
          500: '#8b5cf6',
          600: '#7c3aed',
          700: '#6d28d9',
          800: '#5b21b6',
          900: '#4c1d95',
        },
        darkbg: {
          950: '#0b0c10',
          900: '#111217',
          800: '#1a1c23',
          700: '#252833',
          600: '#323645',
        }
      }
    },
  },
  plugins: [],
}
