import { ChevronDown } from 'lucide-react'

export interface MaterialSelectOption {
  value: string
  label: string
}

interface MaterialSelectProps {
  value: string
  onValueChange: (value: string) => void
  options: MaterialSelectOption[]
  ariaLabel: string
  className?: string
  disabled?: boolean
}

/**
 * A styled native select. It is fully controlled (the Material Tailwind
 * Select only reads its value once, so it had to be remounted on every
 * change), keyboard and screen-reader friendly, and opens the phone's own
 * picker on mobile.
 */
export function MaterialSelect({ value, onValueChange, options, ariaLabel, className, disabled }: MaterialSelectProps) {
  return (
    <span className={`native-select ${className ?? ''}`}>
      <select value={value} onChange={(event) => onValueChange(event.target.value)} aria-label={ariaLabel} disabled={disabled}>
        {options.map((option) => <option key={option.value || '__empty'} value={option.value}>{option.label}</option>)}
      </select>
      <ChevronDown size={14} aria-hidden="true" />
    </span>
  )
}
