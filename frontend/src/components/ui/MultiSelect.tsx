import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Check, ChevronDown, Search, X } from 'lucide-react'

export interface MultiSelectOption {
  value: string
  /** How many emails have this value; shown next to it. */
  count?: number
}

interface MultiSelectProps {
  /** Shown when nothing is chosen, e.g. "Any category". */
  placeholder: string
  ariaLabel: string
  options: MultiSelectOption[]
  value: string[]
  onChange: (value: string[]) => void
  loading?: boolean
}

/** A pick list that allows several values, with search, for long lists of labels. */
export function MultiSelect({ placeholder, ariaLabel, options, value, onChange, loading = false }: MultiSelectProps) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const listId = useId()
  const chosen = useMemo(() => new Set(value.map((item) => item.toLocaleLowerCase())), [value])

  // Values chosen through a link (e.g. from the Knowledge center) stay listed even when not in the options.
  const all = useMemo<MultiSelectOption[]>(() => {
    const known = new Set(options.map((option) => option.value.toLocaleLowerCase()))
    return [...value.filter((item) => !known.has(item.toLocaleLowerCase())).map((item) => ({ value: item })), ...options]
  }, [options, value])
  const shown = useMemo(() => {
    const text = query.trim().toLocaleLowerCase()
    return text ? all.filter((option) => option.value.toLocaleLowerCase().includes(text)) : all
  }, [all, query])

  useEffect(() => {
    if (!open) return
    const close = (event: MouseEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    search.current?.focus()
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  useEffect(() => setActive(0), [query, open])

  function toggle(option: string) {
    const key = option.toLocaleLowerCase()
    onChange(chosen.has(key) ? value.filter((item) => item.toLocaleLowerCase() !== key) : [...value, option])
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'Escape') { event.preventDefault(); setOpen(false); return }
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive((index) => Math.min(shown.length - 1, index + 1)) }
    if (event.key === 'ArrowUp') { event.preventDefault(); setActive((index) => Math.max(0, index - 1)) }
    if (event.key === 'Enter' && shown[active]) { event.preventDefault(); toggle(shown[active].value) }
  }

  const summary = value.length === 0 ? placeholder : value.length === 1 ? value[0] : `${value[0]} +${value.length - 1}`

  return (
    <div className={`multi-select ${open ? 'multi-select-open' : ''}`} ref={root} onKeyDown={onKeyDown}>
      <button type="button" className={`multi-select-trigger ${value.length ? 'multi-select-has-value' : ''}`} aria-haspopup="listbox" aria-expanded={open} aria-controls={listId} aria-label={`${ariaLabel}: ${value.length ? value.join(', ') : placeholder}`} onClick={() => setOpen((next) => !next)}>
        <span className="multi-select-summary" title={value.join(', ') || undefined}>{summary}</span>
        {value.length > 0
          ? <span role="button" tabIndex={-1} className="multi-select-clear" aria-label={`Clear ${ariaLabel}`} onClick={(event) => { event.stopPropagation(); onChange([]) }}><X size={13} /></span>
          : <ChevronDown size={14} aria-hidden="true" />}
      </button>
      {open && (
        <div className="multi-select-popover">
          <label className="multi-select-search"><Search size={14} aria-hidden="true" /><input ref={search} type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search…" aria-label={`Search ${ariaLabel}`} aria-controls={listId} /></label>
          <ul id={listId} role="listbox" aria-multiselectable="true" aria-label={ariaLabel} className="multi-select-list">
            {loading && <li className="multi-select-empty">Loading…</li>}
            {!loading && shown.length === 0 && <li className="multi-select-empty">{all.length ? 'No match' : 'Nothing extracted yet'}</li>}
            {shown.map((option, index) => {
              const selected = chosen.has(option.value.toLocaleLowerCase())
              return (
                <li key={option.value} role="option" aria-selected={selected} className={`multi-select-option ${index === active ? 'multi-select-option-active' : ''}`} onMouseEnter={() => setActive(index)} onMouseDown={(event) => event.preventDefault()} onClick={() => toggle(option.value)}>
                  <span className={`multi-select-check ${selected ? 'multi-select-check-on' : ''}`} aria-hidden="true">{selected && <Check size={11} strokeWidth={3} />}</span>
                  <span className="multi-select-label">{option.value}</span>
                  {option.count !== undefined && <small>{option.count.toLocaleString()}</small>}
                </li>
              )
            })}
          </ul>
          {value.length > 0 && <div className="multi-select-footer"><span>{value.length} selected</span><button type="button" onClick={() => onChange([])}>Clear</button></div>}
        </div>
      )}
    </div>
  )
}
