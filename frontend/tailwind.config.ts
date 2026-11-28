import type { Config } from 'tailwindcss'
import { mtConfig } from '@material-tailwind/react'

export default {
  darkMode: 'class',
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
    './node_modules/@material-tailwind/react/**/*.{js,ts,jsx,tsx}',
  ],
  theme: { extend: {} },
  plugins: [
    mtConfig({
      radius: '0.75rem',
      fonts: { sans: 'Inter' },
      colors: {
        background: '#f5f6f8',
        foreground: '#202333',
        primary: { default: '#7465dd', dark: '#5e50ca', light: '#9286e8', foreground: '#ffffff' },
      },
      darkColors: {
        background: '#171821',
        foreground: '#eff0f7',
        primary: { default: '#a096ff', dark: '#8c80f0', light: '#b6afff', foreground: '#171821' },
      },
    }),
  ],
} satisfies Config
