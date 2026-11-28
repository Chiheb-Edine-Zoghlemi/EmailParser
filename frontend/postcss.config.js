import tailwindcss from 'tailwindcss'
import autoprefixer from 'autoprefixer'
import materialTailwindSelectorFix from './postcss-material-tailwind-selector-fix.js'

export default {
  plugins: [
    tailwindcss(),
    materialTailwindSelectorFix,
    autoprefixer(),
  ],
}
