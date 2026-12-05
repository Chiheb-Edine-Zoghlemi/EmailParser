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
    // Keep in sync with the tokens in src/styles/globals.css and DESIGN.md.
    mtConfig({
      radius: '0.5rem',
      fonts: { sans: 'Inter' },
      colors: {
        background: '#f6f6f7',
        foreground: '#18181b',
        primary: { default: '#18181b', dark: '#09090b', light: '#3f3f46', foreground: '#ffffff' },
      },
      darkColors: {
        background: '#0b0b0c',
        foreground: '#ededee',
        primary: { default: '#ededee', dark: '#ffffff', light: '#c7c7cc', foreground: '#0b0b0c' },
      },
    }),
  ],
} satisfies Config
