import { Select } from '@material-tailwind/react'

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
}

export function MaterialSelect({ value, onValueChange, options, ariaLabel, className }: MaterialSelectProps) {
  const currentLabel = options.find((option) => option.value === value)?.label ?? options[0]?.label ?? 'Choose an option'
  return (
    <Select key={`${ariaLabel}:${value}`} value={value} onValueChange={onValueChange} color="primary" size="sm">
      <Select.Trigger aria-label={ariaLabel} placeholder={currentLabel} className={className} />
      <Select.List>
        {options.map((option) => <Select.Option key={option.value || '__empty'} value={option.value}>{option.label}</Select.Option>)}
      </Select.List>
    </Select>
  )
}
