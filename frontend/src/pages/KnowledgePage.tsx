import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button, Dialog, Input, Typography } from '@material-tailwind/react'
import { ArrowUpRight, Ban, Check, CheckCheck, ChevronDown, CircleAlert, FileType2, Layers3, Lightbulb, LoaderCircle, Plus, RotateCcw, Search, ShieldCheck, Sparkles, Tags, Trash2, Undo2, Users, Wand, X } from 'lucide-react'
import { JobProgress } from '../components/ui/JobProgress'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api, type OrganizeMode } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { BulkLabelAction, KnowledgeConceptDetail, KnowledgeLabel, KnowledgeSectionId } from '../types/dashboard'

const sections = [
  { id: 'categories', label: 'Categories', singular: 'category', plural: 'categories', icon: Layers3, filter: 'category' },
  { id: 'keywords', label: 'Keywords', singular: 'keyword', plural: 'keywords', icon: Tags, filter: 'keyword' },
  { id: 'documents', label: 'Document types', singular: 'document type', plural: 'document types', icon: FileType2, filter: 'document_type' },
  { id: 'entities', label: 'Entities', singular: 'entity', plural: 'entities', icon: Users, filter: 'entity' },
] as const satisfies readonly { id: KnowledgeSectionId; label: string; singular: string; plural: string; icon: typeof Layers3; filter: string }[]

const PAGE = 50
const ENTITY_TYPES = ['company', 'brand', 'organization', 'service', 'government', 'person', 'other'] as const
const LABEL_PREVIEW = 6
const NAME_LIMITS: Record<KnowledgeSectionId, number> = { categories: 100, keywords: 100, documents: 120, entities: 200 }

const labelSourceText: Record<string, string> = {
  user: 'Assigned by you',
  name: 'Same name as this group',
  ai: 'Placed by AI',
}

function emails(count: number) {
  return `${count.toLocaleString()} ${count === 1 ? 'email' : 'emails'}`
}

/** Keeps a selection limited to rows that still exist. */
function usePrunedSelection<T>(selected: Set<T>, setSelected: (next: Set<T>) => void, existing: T[]) {
  useEffect(() => {
    const keep = new Set(existing)
    const next = new Set([...selected].filter((item) => keep.has(item)))
    if (next.size !== selected.size) setSelected(next)
  }, [existing]) // eslint-disable-line react-hooks/exhaustive-deps
}

/** A checkbox that shows "some selected" as a dash. */
function SelectBox({ checked, indeterminate = false, onChange, label }: { checked: boolean; indeterminate?: boolean; onChange: () => void; label: string }) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => { if (ref.current) ref.current.indeterminate = indeterminate && !checked }, [indeterminate, checked])
  return <input ref={ref} type="checkbox" className="table-check" checked={checked} onChange={onChange} aria-label={label} />
}

/** Text that turns into an input on click; Enter or leaving the field saves, Escape cancels. */
function EditableCell({ value, placeholder, maxLength, onSave, disabled, label, multiline = false }: {
  value: string
  placeholder?: string
  maxLength: number
  onSave: (next: string) => void
  disabled?: boolean
  label: string
  multiline?: boolean
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  useEffect(() => { if (!editing) setDraft(value) }, [value, editing])

  function commit() {
    setEditing(false)
    const next = draft.trim().replace(/\s+/g, ' ')
    if (next !== value.trim()) onSave(next)
  }

  if (!editing) {
    return (
      <button type="button" className={`editable-cell ${value ? '' : 'editable-cell-empty'} ${multiline ? 'editable-cell-multiline' : ''}`} onClick={() => setEditing(true)} disabled={disabled} aria-label={`${label}: ${value || 'empty'}. Click to edit`} title="Click to edit">
        {value || placeholder}
      </button>
    )
  }
  return (
    <input
      className="editable-cell-input"
      autoFocus
      value={draft}
      maxLength={maxLength}
      aria-label={label}
      placeholder={placeholder}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') { event.preventDefault(); commit() }
        if (event.key === 'Escape') { event.preventDefault(); setDraft(value); setEditing(false) }
      }}
    />
  )
}

function Panel({ id, icon, title, description, count, open, onToggle, actions, children }: {
  id: string
  icon: ReactNode
  title: string
  description: string
  count: number
  open: boolean
  onToggle: () => void
  actions?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="knowledge-panel knowledge-collapsible">
      <div className="knowledge-panel-heading">
        <button type="button" className="knowledge-collapse-toggle" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          <ChevronDown size={16} className={`knowledge-chevron ${open ? 'knowledge-chevron-open' : ''}`} />
          <span className="knowledge-panel-icon">{icon}</span>
          <span className="knowledge-collapse-copy"><b>{title}</b><small>{description}</small></span>
          <span className="knowledge-collapse-count">{count.toLocaleString()}</span>
        </button>
        {actions && <div className="knowledge-panel-actions">{actions}</div>}
      </div>
      {open && <div id={id}>{children}</div>}
    </section>
  )
}

function TableSearch({ value, onChange, label }: { value: string; onChange: (next: string) => void; label: string }) {
  return <div className="knowledge-concept-search"><Search size={15} /><Input aria-label={label} type="search" value={value} onChange={(event) => onChange(event.target.value)} placeholder={`${label}…`} color="primary" /></div>
}

function MoreRows({ shown, total, onMore }: { shown: number; total: number; onMore: () => void }) {
  if (total <= shown) return null
  return <div className="discovery-more"><Button type="button" variant="ghost" color="primary" size="sm" onClick={onMore}>Show more ({(total - shown).toLocaleString()} left)</Button></div>
}

export function KnowledgePage() {
  const queryClient = useQueryClient()
  const { dashboard, demoMode, accountId } = useOutletContext<AppOutletContext>()
  const [params, setParams] = useSearchParams()
  const activeId = (sections.find((item) => item.id === params.get('tab'))?.id ?? 'categories') as KnowledgeSectionId
  const section = sections.find((item) => item.id === activeId)!
  const [discoveriesOpen, setDiscoveriesOpen] = useState(true)
  const [conceptsOpen, setConceptsOpen] = useState(true)
  const [rejectedOpen, setRejectedOpen] = useState(false)
  const [conceptSearch, setConceptSearch] = useState('')
  const [discoverySearch, setDiscoverySearch] = useState('')
  const [visibleConcepts, setVisibleConcepts] = useState(PAGE)
  const [visibleDiscoveries, setVisibleDiscoveries] = useState(PAGE)
  const [selectedConcepts, setSelectedConcepts] = useState<Set<number>>(new Set())
  const [selectedLabels, setSelectedLabels] = useState<Set<string>>(new Set())
  const [selectedRejected, setSelectedRejected] = useState<Set<string>>(new Set())
  const [expandedLabels, setExpandedLabels] = useState<Set<number>>(new Set())
  const [moveTarget, setMoveTarget] = useState('')
  const [confirmDelete, setConfirmDelete] = useState<number[] | null>(null)
  const [adding, setAdding] = useState(false)
  const [newName, setNewName] = useState('')
  const [newType, setNewType] = useState('company')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const summary = useQuery({ queryKey: ['knowledge-summary'], queryFn: ({ signal }) => api.knowledgeSummary(signal), enabled: !demoMode })
  const sectionData = useQuery({ queryKey: ['knowledge-section', activeId], queryFn: ({ signal }) => api.knowledgeSection(activeId, signal), enabled: !demoMode })
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode })

  const job = dashboard.data?.latest_job
  const jobRunning = ['queued', 'running'].includes(job?.status ?? '')
  const sectionJob = job?.job_type === `knowledge_organize_${activeId}` ? job : null
  const organizing = !!sectionJob && ['queued', 'running'].includes(sectionJob.status)
  const geminiReady = !!settings.data?.gemini_configured && !!settings.data?.gemini_model

  const refresh = () => {
    for (const key of ['knowledge-summary', 'knowledge-section', 'dashboard', 'explorer', 'emails', 'email', 'email-facets', 'entities', 'entity']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }
  const done = (message: string) => { setError(''); setNotice(message); refresh() }
  const failed = (failure: Error) => { setNotice(''); setError(failure.message); refresh() }

  const organize = useMutation({
    mutationFn: (mode: OrganizeMode) => api.organizeKnowledge(activeId, mode),
    onSuccess: () => { setNotice(''); setError(''); void queryClient.invalidateQueries({ queryKey: ['dashboard'] }) },
    onError: failed,
  })
  const bulk = useMutation({
    mutationFn: ({ action, labels, conceptId }: { action: BulkLabelAction; labels: string[]; conceptId?: number | null; message: (changed: number, affected: number) => string }) =>
      api.bulkLabels(activeId, action, labels, conceptId),
    onSuccess: (result, variables) => {
      if (variables.action === 'restore') setSelectedRejected(new Set())
      else setSelectedLabels(new Set())
      setMoveTarget('')
      done(variables.message(result.changed, result.affected_emails))
    },
    onError: failed,
  })
  const update = useMutation({
    mutationFn: ({ id, changes }: { id: number; changes: { name?: string; description?: string | null; entity_type?: string | null; protected?: boolean } }) =>
      api.updateKnowledgeConcept(activeId, id, changes),
    onSuccess: (concept, variables) => done(
      'protected' in variables.changes
        ? concept.protected ? `“${concept.name}” is protected: its emails are never suggested for cleanup.` : `“${concept.name}” is no longer protected from cleanup.`
        : `Saved “${concept.name}”.`,
    ),
    onError: failed,
  })
  const create = useMutation({
    mutationFn: (concept: { name: string; entity_type?: string | null }) => api.createKnowledgeConcept(activeId, concept),
    onSuccess: (concept) => { setAdding(false); setNewName(''); done(`Added “${concept.name}”.`) },
    onError: failed,
  })
  const remove = useMutation({
    mutationFn: (ids: number[]) => api.deleteKnowledgeConcepts(activeId, ids),
    onSuccess: (result) => {
      setConfirmDelete(null)
      setSelectedConcepts(new Set())
      done(`Removed ${result.changed.toLocaleString()} ${result.changed === 1 ? section.singular : section.plural}. Their labels from ${emails(result.affected_emails)} are back in New discoveries.`)
    },
    onError: (failure: Error) => { setConfirmDelete(null); failed(failure) },
  })
  const busy = bulk.isPending || update.isPending || create.isPending || remove.isPending

  const concepts = sectionData.data?.concepts ?? []
  const discoveries = sectionData.data?.discoveries ?? []
  const rejected = sectionData.data?.rejected ?? []
  const conceptRows = useMemo(() => {
    const query = conceptSearch.trim().toLocaleLowerCase()
    if (!query) return concepts
    return concepts.filter((concept) => [concept.name, concept.description ?? '', ...concept.labels.map((label) => label.name)].join(' ').toLocaleLowerCase().includes(query))
  }, [concepts, conceptSearch])
  const discoveryRows = useMemo(() => {
    const query = discoverySearch.trim().toLocaleLowerCase()
    return query ? discoveries.filter((label) => label.name.toLocaleLowerCase().includes(query)) : discoveries
  }, [discoveries, discoverySearch])
  const conceptOptions = useMemo(
    () => [...concepts].sort((a, b) => a.name.localeCompare(b.name)).map((concept) => ({ value: String(concept.id), label: concept.name })),
    [concepts],
  )
  const conceptIds = useMemo(() => concepts.map((concept) => concept.id), [concepts])
  const discoveryNames = useMemo(() => discoveries.map((label) => label.name), [discoveries])
  const rejectedNames = useMemo(() => rejected.map((label) => label.name), [rejected])
  usePrunedSelection(selectedConcepts, setSelectedConcepts, conceptIds)
  usePrunedSelection(selectedLabels, setSelectedLabels, discoveryNames)
  usePrunedSelection(selectedRejected, setSelectedRejected, rejectedNames)

  // A different account (chosen in the sidebar) or tab starts with a clean slate.
  useEffect(() => {
    setConceptSearch('')
    setDiscoverySearch('')
    setVisibleConcepts(PAGE)
    setVisibleDiscoveries(PAGE)
    setSelectedConcepts(new Set())
    setSelectedLabels(new Set())
    setSelectedRejected(new Set())
    setExpandedLabels(new Set())
    setMoveTarget('')
    setAdding(false)
    setNotice('')
    setError('')
  }, [activeId, accountId])

  function selectTab(id: KnowledgeSectionId) {
    setParams((old) => { const next = new URLSearchParams(old); next.set('tab', id); return next }, { replace: true })
    organize.reset()
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = sections[(index + (event.key === 'ArrowRight' ? 1 : sections.length - 1)) % sections.length]
    selectTab(next.id)
    document.getElementById(`knowledge-tab-${next.id}`)?.focus()
  }

  function toggle<T>(set: Set<T>, item: T, apply: (next: Set<T>) => void) {
    const next = new Set(set)
    if (next.has(item)) next.delete(item)
    else next.add(item)
    apply(next)
  }

  /** Select or clear every row that matches the search (not only the rows shown). */
  function toggleAll<T>(rows: T[], set: Set<T>, apply: (next: Set<T>) => void) {
    const all = rows.length > 0 && rows.every((row) => set.has(row))
    const next = new Set(set)
    for (const row of rows) { if (all) next.delete(row); else next.add(row) }
    apply(next)
  }

  function runBulk(action: BulkLabelAction, labels: string[], conceptId?: number | null) {
    if (!labels.length) return
    const count = labels.length
    const what = count === 1 ? `“${labels[0]}”` : `${count.toLocaleString()} labels`
    const target = conceptId ? conceptOptions.find((option) => option.value === String(conceptId))?.label : null
    const messages: Record<BulkLabelAction, (changed: number, affected: number) => string> = {
      confirm: (changed, affected) => target
        ? `Added ${what} to “${target}” (${emails(affected)}).`
        : `Confirmed ${changed.toLocaleString()} ${changed === 1 ? section.singular : section.plural} (${emails(affected)}).`,
      reject: (changed) => `Rejected ${changed.toLocaleString()} ${changed === 1 ? 'label' : 'labels'}. They stay out of New discoveries and AI organization until you restore them.`,
      restore: (changed) => `Restored ${changed.toLocaleString()} ${changed === 1 ? 'label' : 'labels'} to New discoveries.`,
      unassign: (changed) => `Moved ${changed.toLocaleString()} ${changed === 1 ? 'label' : 'labels'} back to New discoveries.`,
    }
    bulk.mutate({ action, labels, conceptId, message: messages[action] })
  }

  function startFullOrganize() {
    const labelCount = sectionData.data?.label_count ?? 0
    const confirmed = window.confirm(activeId === 'entities'
      ? `Organize all ${labelCount.toLocaleString()} entity names with Gemini? It merges different spellings of the same company, brand, or person (for example Amazon.de and Amazon EU into Amazon) and updates every email. Different entities are never grouped together. Entities you created or edited stay as they are.`
      : `Organize all ${labelCount.toLocaleString()} ${section.singular} labels with Gemini? It groups them into a short list of ${section.plural}, merges duplicates, and updates every email. ${section.label} you created or edited, labels you assigned, and rejected labels stay as they are.`,
    )
    if (confirmed) organize.mutate('full')
  }

  function submitNew(event: FormEvent) {
    event.preventDefault()
    if (!newName.trim()) return
    create.mutate({ name: newName.trim(), entity_type: activeId === 'entities' ? newType : null })
  }

  const totals = summary.data
  const counts = [
    { label: 'Categories', value: totals?.category_count, icon: Layers3, tone: 'knowledge-neutral', to: undefined },
    { label: 'Keywords', value: totals?.keyword_count, icon: Tags, tone: 'knowledge-green', to: undefined },
    { label: 'Document types', value: totals?.document_type_count, icon: FileType2, tone: 'knowledge-amber', to: undefined },
    { label: 'Entities', value: totals?.entity_count, icon: Users, tone: 'knowledge-blue', to: '/entities' },
  ]
  const SectionIcon = section.icon
  const loading = sectionData.isPending && !demoMode
  const conceptsShown = conceptRows.slice(0, visibleConcepts)
  const discoveriesShown = discoveryRows.slice(0, visibleDiscoveries)
  const discoverySelection = discoveryRows.map((label) => label.name).filter((name) => selectedLabels.has(name))
  const conceptSelection = conceptRows.map((concept) => concept.id).filter((id) => selectedConcepts.has(id))
  const emailLink = (concept: KnowledgeConceptDetail) => activeId === 'entities' ? `/entities/${concept.id}` : `/emails?${section.filter}=${encodeURIComponent(concept.name)}`

  return (
    <div className="knowledge-page">
      <div className="knowledge-heading">
        <div>
          <Typography as="h1" type="h1" className="knowledge-title">Knowledge center</Typography>
          <p>The AI extracts a category, keywords, a document type, and the companies or people involved from every email. Here they are grouped into short lists you control.</p>
        </div>
        <span className="knowledge-review-badge"><Lightbulb size={15} /><b>{(totals?.unassigned_label_count ?? 0).toLocaleString()}</b><span>labels to review</span></span>
      </div>

      {demoMode && <div className="settings-demo-note">Demo preview: the Knowledge center needs a local archive, so its lists are empty here.</div>}
      {summary.isError && <div className="inline-error" role="alert">Could not load knowledge statistics: {summary.error.message}</div>}

      <section className="knowledge-count-grid" aria-label="Knowledge base counts">
        {counts.map(({ label, value, icon: Icon, tone, to }) => {
          const body = <><span className={`knowledge-count-icon ${tone}`}><Icon size={17} /></span><div><small>{label}</small><b>{value?.toLocaleString() ?? '—'}</b></div>{to && <ArrowUpRight size={14} className="knowledge-count-link" />}</>
          return to
            ? <Link key={label} to={to} className="knowledge-count-tile knowledge-count-tile-link">{body}</Link>
            : <div key={label} className="knowledge-count-tile">{body}</div>
        })}
      </section>

      <div className="knowledge-tabs" role="tablist" aria-label="Knowledge sections">
        {sections.map((item, index) => {
          const Icon = item.icon
          const selected = item.id === activeId
          const count = item.id === 'categories' ? totals?.category_count : item.id === 'keywords' ? totals?.keyword_count : item.id === 'entities' ? totals?.entity_count : totals?.document_type_count
          return (
            <button key={item.id} id={`knowledge-tab-${item.id}`} type="button" role="tab" aria-selected={selected} aria-controls="knowledge-tabpanel" tabIndex={selected ? 0 : -1} className={`knowledge-tab ${selected ? 'knowledge-tab-active' : ''}`} onClick={() => selectTab(item.id)} onKeyDown={(event) => onTabKeyDown(event, index)}>
              <Icon size={15} />{item.label}<span>{count?.toLocaleString() ?? '—'}</span>
            </button>
          )
        })}
      </div>

      <div id="knowledge-tabpanel" role="tabpanel" aria-labelledby={`knowledge-tab-${activeId}`}>
        <div className="knowledge-tab-toolbar">
          <p>{sectionData.data ? <>{sectionData.data.assigned_label_count.toLocaleString()} of {sectionData.data.label_count.toLocaleString()} extracted labels are grouped into {concepts.length.toLocaleString()} {concepts.length === 1 ? section.singular : section.plural}.</> : sectionData.isError ? '' : 'Loading…'}</p>
          <Button type="button" color="primary" className="knowledge-add-button" onClick={startFullOrganize} disabled={!geminiReady || jobRunning || organize.isPending || !sectionData.data?.label_count} title={geminiReady ? undefined : 'Set GEMINI_API_KEY and GEMINI_MODEL to organize with AI'}>
            {organizing || organize.isPending ? <LoaderCircle size={15} className="spin" /> : <Wand size={15} />} Organize {section.plural} with AI
          </Button>
        </div>

        {(organize.isPending || organizing) && <JobProgress job={sectionJob} startingMessage={`Starting to organize ${section.plural}…`} label={`Organizing ${section.plural}`} completedLabel="grouped" />}
        {!organizing && sectionJob?.status === 'completed' && sectionJob.message && <div className="knowledge-notice" role="status">{sectionJob.message}</div>}
        {!organizing && sectionJob?.status === 'failed' && <div className="inline-error" role="alert">{sectionJob.message ?? 'Organizing failed.'}</div>}
        {sectionData.isError && <div className="inline-error" role="alert">Could not load {section.plural}: {sectionData.error.message}</div>}
        {notice && <div className="knowledge-notice" role="status">{notice}<Button aria-label="Dismiss message" onClick={() => setNotice('')}><X size={14} /></Button></div>}
        {error && <div className="inline-error" role="alert">{error}</div>}

        {/* New discoveries: raw labels no concept of this account claims yet. */}
        <Panel
          id="knowledge-discoveries"
          icon={<Sparkles size={16} />}
          title="New discoveries"
          description={`Labels the AI extracted that are not in a ${section.singular} yet. Confirm them as ${section.plural}, add them to one, or reject them.`}
          count={discoveries.length}
          open={discoveriesOpen}
          onToggle={() => setDiscoveriesOpen((open) => !open)}
          actions={discoveries.length > 0 && <Button type="button" variant="outline" color="secondary" size="sm" onClick={() => organize.mutate('new')} disabled={!geminiReady || jobRunning || organize.isPending} title={geminiReady ? `Place every new label into the existing ${section.plural}` : 'Set GEMINI_API_KEY and GEMINI_MODEL to use AI'}><Wand size={13} /> Place with AI</Button>}
        >
          {loading ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading labels…</div>
          ) : sectionData.isError ? null : discoveries.length === 0 ? (
            <div className="knowledge-empty"><span><Check size={18} /></span><b>Everything is grouped</b><small>New labels appear here after emails are analyzed and before they are placed in a {section.singular}.</small></div>
          ) : (
            <>
              <div className="table-toolbar">
                <TableSearch value={discoverySearch} onChange={(next) => { setDiscoverySearch(next); setVisibleDiscoveries(PAGE) }} label="Search new labels" />
                {discoverySelection.length > 0 && <div className="table-bulk" role="region" aria-label="Selected new labels">
                  <b>{discoverySelection.length.toLocaleString()} selected</b>
                  <Button type="button" color="primary" size="sm" disabled={busy} onClick={() => runBulk('confirm', discoverySelection)} title={`Make each selected label its own ${section.singular}`}><CheckCheck size={13} /> Confirm</Button>
                  {conceptOptions.length > 0 && <MaterialSelect value={moveTarget} onValueChange={(value) => { setMoveTarget(value); if (value) runBulk('confirm', discoverySelection, Number(value)) }} ariaLabel={`Add the selected labels to a ${section.singular}`} className="discovery-select" options={[{ value: '', label: `Add to ${section.singular}…` }, ...conceptOptions]} />}
                  <Button type="button" variant="outline" color="error" size="sm" disabled={busy} onClick={() => runBulk('reject', discoverySelection)}><Ban size={13} /> Reject</Button>
                  <Button type="button" variant="ghost" color="secondary" size="sm" onClick={() => setSelectedLabels(new Set())}>Clear</Button>
                </div>}
              </div>
              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th className="col-check"><SelectBox checked={discoveryRows.length > 0 && discoverySelection.length === discoveryRows.length} indeterminate={discoverySelection.length > 0} onChange={() => toggleAll(discoveryRows.map((label) => label.name), selectedLabels, setSelectedLabels)} label={discoverySearch ? 'Select all matching labels' : 'Select all new labels'} /></th>
                      <th>Label</th>
                      <th className="col-number">Emails</th>
                      <th className="col-actions">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {discoveriesShown.map((label: KnowledgeLabel) => {
                      const selected = selectedLabels.has(label.name)
                      return (
                        <tr key={label.name} className={selected ? 'data-row-selected' : ''}>
                          <td className="col-check"><SelectBox checked={selected} onChange={() => toggle(selectedLabels, label.name, setSelectedLabels)} label={`Select “${label.name}”`} /></td>
                          <td data-label="Label"><b className="cell-strong">{label.name}</b></td>
                          <td data-label="Emails" className="col-number">{label.email_count.toLocaleString()}</td>
                          <td data-label="Actions" className="col-actions">
                            <div className="row-actions">
                              <Button type="button" variant="ghost" color="primary" size="sm" disabled={busy} onClick={() => runBulk('confirm', [label.name])} title={`Make “${label.name}” a ${section.singular}`}><Check size={13} /> Confirm</Button>
                              {conceptOptions.length > 0 && <MaterialSelect value="" onValueChange={(value) => { if (value) runBulk('confirm', [label.name], Number(value)) }} ariaLabel={`Add “${label.name}” to a ${section.singular}`} className="discovery-select" options={[{ value: '', label: `Add to…` }, ...conceptOptions]} />}
                              <Button type="button" variant="ghost" color="error" size="sm" disabled={busy} onClick={() => runBulk('reject', [label.name])} aria-label={`Reject “${label.name}”`} title="Reject"><Ban size={13} /></Button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              {discoveryRows.length === 0 && <div className="knowledge-empty knowledge-filter-empty"><b>No new labels match your search</b></div>}
              <MoreRows shown={visibleDiscoveries} total={discoveryRows.length} onMore={() => setVisibleDiscoveries((count) => count + PAGE)} />
            </>
          )}
        </Panel>

        {/* The account's concepts: an editable table. */}
        <Panel
          id="knowledge-concepts"
          icon={<SectionIcon size={16} />}
          title={`Your ${section.plural}`}
          description={`The short list used across this account. Click a name or description to edit it; each row shows the extracted labels grouped into it.`}
          count={concepts.length}
          open={conceptsOpen}
          onToggle={() => setConceptsOpen((open) => !open)}
          actions={<Button type="button" color="primary" size="sm" onClick={() => { setAdding(true); setConceptsOpen(true) }} disabled={adding}><Plus size={13} /> Add {section.singular}</Button>}
        >
          <div className="table-toolbar">
            <TableSearch value={conceptSearch} onChange={(next) => { setConceptSearch(next); setVisibleConcepts(PAGE) }} label={`Search ${section.plural} and labels`} />
            {conceptSelection.length > 0 && <div className="table-bulk" role="region" aria-label={`Selected ${section.plural}`}>
              <b>{conceptSelection.length.toLocaleString()} selected</b>
              <Button type="button" variant="outline" color="error" size="sm" disabled={busy} onClick={() => setConfirmDelete(conceptSelection)}><Trash2 size={13} /> Delete</Button>
              <Button type="button" variant="ghost" color="secondary" size="sm" onClick={() => setSelectedConcepts(new Set())}>Clear</Button>
            </div>}
          </div>
          {adding && (
            <form className="table-add-row" onSubmit={submitNew}>
              <Input autoFocus value={newName} maxLength={NAME_LIMITS[activeId]} onChange={(event) => setNewName(event.target.value)} placeholder={`New ${section.singular} name`} aria-label={`New ${section.singular} name`} color="primary" />
              {activeId === 'entities' && <MaterialSelect value={newType} onValueChange={setNewType} ariaLabel="Entity type" className="email-filter-select" options={ENTITY_TYPES.map((type) => ({ value: type, label: type.charAt(0).toUpperCase() + type.slice(1) }))} />}
              <Button type="submit" color="primary" size="sm" disabled={create.isPending || !newName.trim()}>{create.isPending ? <LoaderCircle size={13} className="spin" /> : <Check size={13} />} Add</Button>
              <Button type="button" variant="ghost" color="secondary" size="sm" onClick={() => { setAdding(false); setNewName('') }}>Cancel</Button>
            </form>
          )}
          {loading ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading {section.plural}…</div>
          ) : sectionData.isError ? null : conceptRows.length === 0 ? (
            <div className="knowledge-empty"><span><SectionIcon size={18} /></span><b>{conceptSearch ? `No matching ${section.plural}` : `No ${section.plural} yet`}</b><small>{conceptSearch ? 'Try a different search.' : 'Add one yourself, confirm new discoveries, or organize the extracted labels with AI.'}</small></div>
          ) : (
            <>
              <div className="data-table-wrap">
                <table className="data-table data-table-concepts">
                  <thead>
                    <tr>
                      <th className="col-check"><SelectBox checked={conceptSelection.length === conceptRows.length} indeterminate={conceptSelection.length > 0} onChange={() => toggleAll(conceptRows.map((concept) => concept.id), selectedConcepts, setSelectedConcepts)} label={conceptSearch ? `Select all matching ${section.plural}` : `Select all ${section.plural}`} /></th>
                      <th className="col-name">Name</th>
                      {activeId === 'entities' && <th>Type</th>}
                      <th className="col-description">Description</th>
                      <th className="col-labels">Grouped labels</th>
                      <th className="col-number">Emails</th>
                      {activeId === 'categories' && <th>Cleanup</th>}
                      <th className="col-actions"><span className="visually-hidden">Actions</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {conceptsShown.map((concept) => {
                      const selected = selectedConcepts.has(concept.id)
                      const expanded = expandedLabels.has(concept.id)
                      const labels = expanded ? concept.labels : concept.labels.slice(0, LABEL_PREVIEW)
                      return (
                        <tr key={concept.id} className={selected ? 'data-row-selected' : ''}>
                          <td className="col-check"><SelectBox checked={selected} onChange={() => toggle(selectedConcepts, concept.id, setSelectedConcepts)} label={`Select “${concept.name}”`} /></td>
                          <td data-label="Name" className="col-name">
                            <EditableCell value={concept.name} maxLength={NAME_LIMITS[activeId]} label={`Name of ${concept.name}`} disabled={busy} onSave={(next) => { if (next) update.mutate({ id: concept.id, changes: { name: next } }) }} />
                            {concept.user_defined && <span className="knowledge-owner-chip" title="Created or edited by you. AI organization keeps it.">Yours</span>}
                          </td>
                          {activeId === 'entities' && <td data-label="Type"><MaterialSelect value={concept.entity_type ?? 'other'} onValueChange={(value) => update.mutate({ id: concept.id, changes: { entity_type: value } })} ariaLabel={`Type of ${concept.name}`} className="table-select" options={ENTITY_TYPES.map((type) => ({ value: type, label: type.charAt(0).toUpperCase() + type.slice(1) }))} /></td>}
                          <td data-label="Description" className="col-description"><EditableCell value={concept.description ?? ''} placeholder="Add a description" maxLength={1000} label={`Description of ${concept.name}`} disabled={busy} multiline onSave={(next) => update.mutate({ id: concept.id, changes: { description: next || null } })} /></td>
                          <td data-label="Labels" className="col-labels">
                            {concept.labels.length === 0 ? <span className="cell-muted">None yet</span> : (
                              <div className="knowledge-label-chips" aria-label={`Labels grouped into ${concept.name}`}>
                                {labels.map((label) => (
                                  <span key={label.name} className={`knowledge-label-chip knowledge-label-${label.assigned_by}`} title={`${labelSourceText[label.assigned_by ?? ''] ?? ''} · ${emails(label.email_count)}`}>
                                    {label.name}<small>{label.email_count.toLocaleString()}</small>
                                    {label.assigned_by !== 'name' && <button type="button" aria-label={`Move “${label.name}” back to New discoveries`} onClick={() => runBulk('unassign', [label.name])} disabled={busy}><X size={11} /></button>}
                                  </span>
                                ))}
                                {concept.labels.length > LABEL_PREVIEW && <button type="button" className="knowledge-label-more" onClick={() => toggle(expandedLabels, concept.id, setExpandedLabels)}>{expanded ? 'Show fewer' : `+${concept.labels.length - LABEL_PREVIEW} more`}</button>}
                              </div>
                            )}
                          </td>
                          <td data-label="Emails" className="col-number">
                            {concept.email_count > 0 ? <Link className="knowledge-usage-link" to={emailLink(concept)}>{concept.email_count.toLocaleString()} <ArrowUpRight size={12} /></Link> : <span className="cell-muted">0</span>}
                          </td>
                          {activeId === 'categories' && <td data-label="Cleanup"><button type="button" className={`knowledge-protect ${concept.protected ? 'knowledge-protect-on' : ''}`} aria-pressed={!!concept.protected} onClick={() => update.mutate({ id: concept.id, changes: { protected: !concept.protected } })} disabled={busy} title="Emails in a protected category are never suggested for cleanup"><ShieldCheck size={13} /> {concept.protected ? 'Protected' : 'Protect'}</button></td>}
                          <td className="col-actions"><Button type="button" variant="ghost" color="error" size="sm" onClick={() => setConfirmDelete([concept.id])} disabled={busy} aria-label={`Delete “${concept.name}”`} title="Delete"><Trash2 size={14} /></Button></td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <MoreRows shown={visibleConcepts} total={conceptRows.length} onMore={() => setVisibleConcepts((count) => count + PAGE)} />
            </>
          )}
          <div className="knowledge-safety-note"><CircleAlert size={14} /><span>{section.label} you add, rename, or assign labels to are kept when AI organizes the list. Changes are recorded in knowledge history.</span></div>
        </Panel>

        {/* Rejected labels, which can be restored. */}
        {rejected.length > 0 && (
          <Panel
            id="knowledge-rejected"
            icon={<Ban size={16} />}
            title="Rejected labels"
            description="Labels you rejected. They stay out of New discoveries and AI organization until you restore them."
            count={rejected.length}
            open={rejectedOpen}
            onToggle={() => setRejectedOpen((open) => !open)}
            actions={selectedRejected.size > 0 && <Button type="button" variant="outline" color="secondary" size="sm" disabled={busy} onClick={() => runBulk('restore', [...selectedRejected])}><Undo2 size={13} /> Restore {selectedRejected.size.toLocaleString()}</Button>}
          >
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="col-check"><SelectBox checked={selectedRejected.size === rejected.length} indeterminate={selectedRejected.size > 0} onChange={() => toggleAll(rejectedNames, selectedRejected, setSelectedRejected)} label="Select all rejected labels" /></th>
                    <th>Label</th>
                    <th className="col-number">Emails</th>
                    <th className="col-actions"><span className="visually-hidden">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {rejected.map((label) => (
                    <tr key={label.name} className={selectedRejected.has(label.name) ? 'data-row-selected' : ''}>
                      <td className="col-check"><SelectBox checked={selectedRejected.has(label.name)} onChange={() => toggle(selectedRejected, label.name, setSelectedRejected)} label={`Select “${label.name}”`} /></td>
                      <td data-label="Label">{label.name}</td>
                      <td data-label="Emails" className="col-number">{label.email_count.toLocaleString()}</td>
                      <td className="col-actions"><Button type="button" variant="ghost" color="secondary" size="sm" disabled={busy} onClick={() => runBulk('restore', [label.name])}><RotateCcw size={13} /> Restore</Button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        )}
      </div>

      <Dialog open={confirmDelete !== null} onOpenChange={(next) => { const open = typeof next === 'function' ? next(confirmDelete !== null) : next; if (!open) setConfirmDelete(null) }} size="xs">
        <Dialog.Overlay className="knowledge-dialog-overlay" />
        <Dialog.Content className="knowledge-dialog-content">
          <Typography as="h2" type="h4">
            {confirmDelete?.length === 1
              ? `Delete “${concepts.find((concept) => concept.id === confirmDelete[0])?.name ?? section.singular}”?`
              : `Delete ${confirmDelete?.length.toLocaleString()} ${section.plural}?`}
          </Typography>
          <p>{confirmDelete?.length === 1 ? `The ${section.singular} is` : `These ${section.plural} are`} removed from this account’s list and from their emails. The labels grouped into {confirmDelete?.length === 1 ? 'it' : 'them'} go back to New discoveries, so you can place them elsewhere. Email content stays in your archive.</p>
          <div className="knowledge-dialog-actions"><Button type="button" variant="outline" color="secondary" onClick={() => setConfirmDelete(null)}>Cancel</Button><Button type="button" color="error" disabled={remove.isPending || !confirmDelete} onClick={() => confirmDelete && remove.mutate(confirmDelete)}>{remove.isPending ? <LoaderCircle size={15} className="spin" /> : <Trash2 size={15} />}Delete</Button></div>
        </Dialog.Content>
      </Dialog>
    </div>
  )
}
