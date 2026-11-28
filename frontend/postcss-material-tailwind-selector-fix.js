const materialTailwindSelectorFix = {
  postcssPlugin: 'material-tailwind-data-slot-selector-fix',
  Rule(rule) {
    if (!rule.selector?.includes('data-slot=')) return
    rule.selector = rule.selector.replace(/\sdata-slot=([\w-]+)/g, ' [data-slot="$1"]')
  },
}

export default materialTailwindSelectorFix
