import { useMemo, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button, Dialog, Input, Textarea, Typography } from '@material-tailwind/react'
import { ArrowUpRight, Check, ShieldCheck, ChevronDown, CircleAlert, FileType2, Layers3, Lightbulb, LoaderCircle, Pencil, Plus, Search, Sparkles, Tags, Trash2, Users, Wand, X } from 'lucide-react'
import { JobProgress } from '../components/ui/JobProgress'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api, type OrganizeMode } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { KnowledgeConcept, KnowledgeConceptDetail, KnowledgeLabel, KnowledgeSectionId } from '../types/dashboard'

const sections = [
  { id: 'categories', label: 'Categories', singular: 'category', plural: 'categories', icon: Layers3, filter: 'category' },
  { id: 'keywords', label: 'Keywords', singular: 'keyword', plural: 'keywords', icon: Tags, filter: 'keyword' },
  { id: 'documents', label: 'Document types', singular: 'document type', plural: 'document types', icon: FileType2, filter: 'document_type' },
  { id: 'entities', label: 'Entities', singular: 'entity', plural: 'entities', icon: Users, filter: 'entity' },
] as const satisfies readonly { id: KnowledgeSectionId; label: string; singular: string; plural: string; icon: typeof Layers3; filter: string }[]

const DISCOVERY_PAGE = 40
const ENTITY_TYPES = ['company', 'brand', 'organization', 'service', 'government', 'person', 'other'] as const
const LABEL_PREVIEW = 8

type Editor =
  | { mode: 'create' }
  | { mode: 'edit'; concept: KnowledgeConcept }
  | { mode: 'from-label'; label: KnowledgeLabel }

const labelSourceText: Record<string, string> = {
  user: 'Assigned by you',
  name: 'Same name as this group',
  ai: 'Placed by AI',
}

function emails(count: number) {
  return `${count.toLocaleString()} ${count === 1 ? 'email' : 'emails'}`
}

function Collapsible({ id, icon, title, description, count, open, onToggle, actions, children }: {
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

export function KnowledgePage() {
  const queryClient = useQueryClient()
  const { dashboard, demoMode } = useOutletContext<AppOutletContext>()
  const [params, setParams] = useSearchParams()
  const activeId = (sections.find((item) => item.id === params.get('tab'))?.id ?? 'categories') as KnowledgeSectionId
  const section = sections.find((item) => item.id === activeId)!
  const [discoveriesOpen, setDiscoveriesOpen] = useState(true)
  const [conceptsOpen, setConceptsOpen] = useState(true)
  const [search, setSearch] = useState('')
  const [discoverySearch, setDiscoverySearch] = useState('')
  const [visibleDiscoveries, setVisibleDiscoveries] = useState(DISCOVERY_PAGE)
  const [expandedLabels, setExpandedLabels] = useState<Set<number>>(new Set())
  const [editor, setEditor] = useState<Editor | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeConcept | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [entityType, setEntityType] = useState('company')
  const [notice, setNotice] = useState('')

  const summary = useQuery({ queryKey: ['knowledge-summary'], queryFn: ({ signal }) => api.knowledgeSummary(signal), enabled: !demoMode })
  const sectionData = useQuery({ queryKey: ['knowledge-section', activeId], queryFn: ({ signal }) => api.knowledgeSection(activeId, signal), enabled: !demoMode })
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode })

  const job = dashboard.data?.latest_job
  const jobRunning = ['queued', 'running'].includes(job?.status ?? '')
  const sectionJob = job?.job_type === `knowledge_organize_${activeId}` ? job : null
  const organizing = !!sectionJob && ['queued', 'running'].includes(sectionJob.status)
  const geminiReady = !!settings.data?.gemini_configured && !!settings.data?.gemini_model

  const refresh = () => {
    for (const key of ['knowledge-summary', 'knowledge-section', 'dashboard', 'explorer', 'emails', 'email']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }

  const organize = useMutation({
    mutationFn: (mode: OrganizeMode) => api.organizeKnowledge(activeId, mode),
    onSuccess: () => { setNotice(''); void queryClient.invalidateQueries({ queryKey: ['dashboard'] }) },
  })
  const assign = useMutation({
    // `message` is only for the confirmation shown afterwards; it is not sent.
    mutationFn: ({ message: _message, ...assignment }: { label: string; concept_id?: number | null; new_concept_name?: string | null; message: string }) =>
      api.assignLabel(activeId, assignment),
    onSuccess: (_result, variables) => { setNotice(variables.message); setEditor(null); refresh() },
  })
  const saveConcept = useMutation({
    mutationFn: ({ target, value, detail }: { target: Editor; value: string; detail: string }) =>
      target.mode === 'edit'
        ? api.updateKnowledgeConcept(activeId, target.concept.id, { name: value, description: detail || null, entity_type: activeId === 'entities' ? entityType : null })
        : api.createKnowledgeConcept(activeId, { name: value, description: detail || null, entity_type: activeId === 'entities' ? entityType : null }),
    onSuccess: (concept, variables) => {
      setNotice(`${variables.target.mode === 'edit' ? 'Updated' : 'Added'} “${concept.name}”.`)
      setEditor(null)
      refresh()
    },
  })
  const protect = useMutation({
    mutationFn: (concept: KnowledgeConcept) => api.updateKnowledgeConcept(activeId, concept.id, { protected: !concept.protected }),
    onSuccess: (concept) => { setNotice(concept.protected ? `“${concept.name}” is protected: its emails are never suggested for cleanup.` : `“${concept.name}” is no longer protected from cleanup.`); refresh() },
  })
  const removeConcept = useMutation({
    mutationFn: (concept: KnowledgeConcept) => api.deleteKnowledgeConcept(activeId, concept.id),
    onSuccess: (result, concept) => {
      setNotice(`Removed “${concept.name}”. Its labels from ${result.affected_emails.toLocaleString()} emails are back in New discoveries.`)
      setDeleteTarget(null)
      refresh()
    },
  })

  const concepts = sectionData.data?.concepts ?? []
  const discoveries = sectionData.data?.discoveries ?? []
  const conceptRows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase()
    if (!query) return concepts
    return concepts.filter((concept) => [concept.name, concept.description ?? '', ...concept.labels.map((label) => label.name)].join(' ').toLocaleLowerCase().includes(query))
  }, [concepts, search])
  const discoveryRows = useMemo(() => {
    const query = discoverySearch.trim().toLocaleLowerCase()
    return query ? discoveries.filter((label) => label.name.toLocaleLowerCase().includes(query)) : discoveries
  }, [discoveries, discoverySearch])
  const conceptOptions = useMemo(
    () => [...concepts].sort((a, b) => a.name.localeCompare(b.name)).map((concept) => ({ value: String(concept.id), label: concept.name })),
    [concepts],
  )

  function selectTab(id: KnowledgeSectionId) {
    setParams((old) => { const next = new URLSearchParams(old); next.set('tab', id); return next }, { replace: true })
    setSearch('')
    setDiscoverySearch('')
    setVisibleDiscoveries(DISCOVERY_PAGE)
    setExpandedLabels(new Set())
    setNotice('')
    organize.reset()
    assign.reset()
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = sections[(index + (event.key === 'ArrowRight' ? 1 : sections.length - 1)) % sections.length]
    selectTab(next.id)
    document.getElementById(`knowledge-tab-${next.id}`)?.focus()
  }

  function openEditor(target: Editor) {
    setNotice('')
    setName(target.mode === 'edit' ? target.concept.name : target.mode === 'from-label' ? target.label.name : '')
    setDescription(target.mode === 'edit' ? target.concept.description ?? '' : '')
    setEntityType(target.mode === 'edit' ? target.concept.entity_type ?? 'other' : 'company')
    setEditor(target)
    saveConcept.reset()
    assign.reset()
  }

  function submitEditor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editor || !name.trim()) return
    if (editor.mode === 'from-label') {
      assign.mutate({ label: editor.label.name, new_concept_name: name.trim(), message: `Created “${name.trim()}” from “${editor.label.name}”.` })
    } else {
      saveConcept.mutate({ target: editor, value: name.trim(), detail: description.trim() })
    }
  }

  function startFullOrganize() {
    const labelCount = sectionData.data?.label_count ?? 0
    const confirmed = window.confirm(activeId === 'entities'
      ? `Organize all ${labelCount.toLocaleString()} entity names with Gemini? It merges different spellings of the same company, brand, or person (for example Amazon.de and Amazon EU into Amazon) and updates every email. Different entities are never grouped together. Entities you created or edited stay as they are.`
      : `Organize all ${labelCount.toLocaleString()} ${section.singular} labels with Gemini? It groups them into a short list of ${section.plural}, merges duplicates, and updates every email. ${section.label} you created or edited and labels you assigned stay as they are.`,
    )
    if (confirmed) organize.mutate('full')
  }

  const totals = summary.data
  const counts = [
    { label: 'Categories', value: totals?.category_count, icon: Layers3, tone: 'knowledge-neutral', to: undefined },
    { label: 'Keywords', value: totals?.keyword_count, icon: Tags, tone: 'knowledge-green', to: undefined },
    { label: 'Document types', value: totals?.document_type_count, icon: FileType2, tone: 'knowledge-amber', to: undefined },
    { label: 'Entities', value: totals?.entity_count, icon: Users, tone: 'knowledge-blue', to: '/entities' },
  ]
  const SectionIcon = section.icon
  const editorTitle = editor?.mode === 'edit' ? `Edit ${section.singular}` : editor?.mode === 'from-label' ? `New ${section.singular} from “${editor.label.name}”` : `Add ${section.singular}`
  const editorError = saveConcept.error?.message ?? assign.error?.message

  return (
    <div className="knowledge-page">
      <div className="knowledge-heading">
        <div>
          
          <Typography as="h1" type="h1" className="knowledge-title">Knowledge center</Typography>
          <p>The AI extracts a category, keywords, and a document type from every email. Here they are grouped into short lists you control.</p>
        </div>
        <span className="knowledge-review-badge"><Lightbulb size={15} /><b>{(totals?.unassigned_label_count ?? 0).toLocaleString()}</b><span>labels to review</span></span>
      </div>

      {demoMode && <div className="settings-demo-note">Demo preview: the Knowledge center needs a local archive, so its lists are empty here.</div>}
      {summary.isError && <div className="inline-error" role="alert">Could not load knowledge statistics. Check that the API is running.</div>}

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
          <p>{sectionData.data ? <>{sectionData.data.assigned_label_count.toLocaleString()} of {sectionData.data.label_count.toLocaleString()} extracted labels are grouped into {concepts.length.toLocaleString()} {concepts.length === 1 ? section.singular : section.plural}.</> : 'Loading…'}</p>
          <Button type="button" color="primary" className="knowledge-add-button" onClick={startFullOrganize} disabled={!geminiReady || jobRunning || organize.isPending || !sectionData.data?.label_count} title={geminiReady ? undefined : 'Set GEMINI_API_KEY and GEMINI_MODEL to organize with AI'}>
            {organizing || organize.isPending ? <LoaderCircle size={15} className="spin" /> : <Wand size={15} />} Organize {section.plural} with AI
          </Button>
        </div>

        {(organize.isPending || organizing) && <JobProgress job={sectionJob} startingMessage={`Starting to organize ${section.plural}…`} label={`Organizing ${section.plural}`} completedLabel="grouped" />}
        {!organizing && sectionJob?.status === 'completed' && sectionJob.message && <div className="knowledge-notice" role="status">{sectionJob.message}</div>}
        {!organizing && sectionJob?.status === 'failed' && <div className="inline-error" role="alert">{sectionJob.message ?? 'Organizing failed.'}</div>}
        {organize.isError && <div className="inline-error" role="alert">{organize.error.message}</div>}
        {sectionData.isError && <div className="inline-error" role="alert">Could not load {section.plural}. Check that the API is running.</div>}
        {notice && <div className="knowledge-notice" role="status">{notice}<Button aria-label="Dismiss message" onClick={() => setNotice('')}><X size={14} /></Button></div>}
        {assign.isError && !editor && <div className="inline-error" role="alert">{assign.error.message}</div>}

        <Collapsible
          id="knowledge-discoveries"
          icon={<Sparkles size={16} />}
          title="New discoveries"
          description={`Labels the AI extracted that are not in a ${section.singular} yet. Add each to a ${section.singular}, make it a new one, or let AI place them.`}
          count={discoveries.length}
          open={discoveriesOpen}
          onToggle={() => setDiscoveriesOpen((open) => !open)}
          actions={discoveries.length > 0 && <Button type="button" variant="outline" color="secondary" size="sm" onClick={() => organize.mutate('new')} disabled={!geminiReady || jobRunning || organize.isPending} title={geminiReady ? `Place every new label into the existing ${section.plural}` : 'Set GEMINI_API_KEY and GEMINI_MODEL to use AI'}><Wand size={13} /> Place with AI</Button>}
        >
          {sectionData.isPending && !demoMode ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading labels…</div>
          ) : discoveries.length === 0 ? (
            <div className="knowledge-empty"><span><Check size={18} /></span><b>Everything is grouped</b><small>New labels appear here after emails are analyzed and before they are placed in a {section.singular}.</small></div>
          ) : (
            <>
              {discoveries.length > 8 && <div className="knowledge-concept-search"><Search size={15} /><Input aria-label="Search new discoveries" type="search" value={discoverySearch} onChange={(event) => { setDiscoverySearch(event.target.value); setVisibleDiscoveries(DISCOVERY_PAGE) }} placeholder="Search new labels…" color="primary" /></div>}
              <ul className="discovery-list">
                {discoveryRows.slice(0, visibleDiscoveries).map((label) => (
                  <li key={label.name} className="discovery-row">
                    <div className="discovery-copy"><b>{label.name}</b><small>{emails(label.email_count)}</small></div>
                    <div className="discovery-actions">
                      {conceptOptions.length > 0 && <MaterialSelect value="" onValueChange={(value) => { if (value) { const target = conceptOptions.find((option) => option.value === value); assign.mutate({ label: label.name, concept_id: Number(value), message: `Added “${label.name}” to “${target?.label}”.` }) } }} ariaLabel={`Add “${label.name}” to a ${section.singular}`} className="discovery-select" options={[{ value: '', label: `Add to ${section.singular}…` }, ...conceptOptions]} />}
                      <Button type="button" variant="outline" color="secondary" size="sm" onClick={() => openEditor({ mode: 'from-label', label })} disabled={assign.isPending}><Plus size={13} /> New {section.singular}</Button>
                    </div>
                  </li>
                ))}
              </ul>
              {discoveryRows.length === 0 && <div className="knowledge-empty knowledge-filter-empty"><b>No new labels match your search</b></div>}
              {discoveryRows.length > visibleDiscoveries && <div className="discovery-more"><Button type="button" variant="ghost" color="primary" size="sm" onClick={() => setVisibleDiscoveries((count) => count + DISCOVERY_PAGE)}>Show more ({(discoveryRows.length - visibleDiscoveries).toLocaleString()} left)</Button></div>}
            </>
          )}
        </Collapsible>

        <Collapsible
          id="knowledge-concepts"
          icon={<SectionIcon size={16} />}
          title={`Your ${section.plural}`}
          description={`The short list used across your mailbox. Each ${section.singular} shows the extracted labels grouped into it.`}
          count={concepts.length}
          open={conceptsOpen}
          onToggle={() => setConceptsOpen((open) => !open)}
          actions={<Button type="button" color="primary" size="sm" onClick={() => openEditor({ mode: 'create' })}><Plus size={13} /> Add {section.singular}</Button>}
        >
          {concepts.length > 6 && <div className="knowledge-concept-search"><Search size={15} /><Input aria-label={`Search ${section.plural}`} type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={`Search ${section.plural} and their labels…`} color="primary" /></div>}
          {sectionData.isPending && !demoMode ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading {section.plural}…</div>
          ) : conceptRows.length === 0 ? (
            <div className="knowledge-empty"><span><SectionIcon size={18} /></span><b>{search ? `No matching ${section.plural}` : `No ${section.plural} yet`}</b><small>{search ? 'Try a different search.' : `Add one yourself, or organize the extracted labels with AI.`}</small></div>
          ) : (
            <div className="knowledge-concept-grid">
              {conceptRows.map((concept: KnowledgeConceptDetail) => {
                const expanded = expandedLabels.has(concept.id)
                const shown = expanded ? concept.labels : concept.labels.slice(0, LABEL_PREVIEW)
                return (
                  <article key={concept.id} className="knowledge-concept-card">
                    <div className="knowledge-concept-head">
                      <div><h3>{concept.name}</h3>{concept.entity_type && <span className="knowledge-type-chip">{concept.entity_type}</span>}{concept.user_defined && <span className="knowledge-owner-chip" title="Created or edited by you. AI organization keeps it.">Yours</span>}</div>
                      {concept.email_count > 0
                        ? <Link className="knowledge-usage-link" to={activeId === 'entities' ? `/entities/${concept.id}` : `/emails?${section.filter}=${encodeURIComponent(concept.name)}`}>{emails(concept.email_count)} <ArrowUpRight size={12} /></Link>
                        : <span className="knowledge-usage-link knowledge-usage-empty">No emails</span>}
                    </div>
                    {concept.description && <p className="knowledge-concept-description">{concept.description}</p>}
                    {activeId === 'categories' && <button type="button" className={`knowledge-protect ${concept.protected ? 'knowledge-protect-on' : ''}`} aria-pressed={!!concept.protected} onClick={() => protect.mutate(concept)} disabled={protect.isPending} title="Emails in a protected category are never suggested for cleanup"><ShieldCheck size={13} /> {concept.protected ? 'Protected from cleanup' : 'Protect from cleanup'}</button>}
                    {concept.labels.length > 0 && (
                      <div className="knowledge-label-chips" aria-label={`Labels grouped into ${concept.name}`}>
                        {shown.map((label) => (
                          <span key={label.name} className={`knowledge-label-chip knowledge-label-${label.assigned_by}`} title={`${labelSourceText[label.assigned_by ?? ''] ?? ''} · ${emails(label.email_count)}`}>
                            {label.name}<small>{label.email_count.toLocaleString()}</small>
                            {label.assigned_by !== 'name' && <button type="button" aria-label={`Move “${label.name}” back to New discoveries`} onClick={() => assign.mutate({ label: label.name, concept_id: null, message: `Moved “${label.name}” back to New discoveries.` })} disabled={assign.isPending}><X size={11} /></button>}
                          </span>
                        ))}
                        {concept.labels.length > LABEL_PREVIEW && <button type="button" className="knowledge-label-more" onClick={() => setExpandedLabels((old) => { const next = new Set(old); if (expanded) next.delete(concept.id); else next.add(concept.id); return next })}>{expanded ? 'Show fewer' : `+${concept.labels.length - LABEL_PREVIEW} more`}</button>}
                      </div>
                    )}
                    <div className="knowledge-concept-actions">
                      <Button type="button" variant="outline" color="secondary" size="sm" onClick={() => openEditor({ mode: 'edit', concept })}><Pencil size={13} /> Edit</Button>
                      <Button type="button" variant="outline" color="error" size="sm" onClick={() => { setNotice(''); removeConcept.reset(); setDeleteTarget(concept) }}><Trash2 size={13} /> Remove</Button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
          <div className="knowledge-safety-note"><CircleAlert size={14} /><span>{section.label} you add, rename, or assign labels to are kept when AI organizes the list. Changes are recorded in knowledge history.</span></div>
        </Collapsible>
      </div>

      <Dialog open={Boolean(editor)} onOpenChange={(next) => { const open = typeof next === 'function' ? next(Boolean(editor)) : next; if (!open) setEditor(null) }} size="sm">
        <Dialog.Overlay className="knowledge-dialog-overlay" />
        <Dialog.Content className="knowledge-dialog-content">
          <form onSubmit={submitEditor}>
            <Typography as="h2" type="h4">{editorTitle}</Typography>
            {editor?.mode === 'from-label' && <p className="knowledge-dialog-hint">The label “{editor.label.name}” and its {emails(editor.label.email_count)} move into this new {section.singular}. Change the name if you like.</p>}
            <label className="knowledge-editor-field"><span>Name</span><Input autoFocus value={name} maxLength={activeId === 'entities' ? 200 : activeId === 'documents' ? 120 : 100} onChange={(event) => setName(event.target.value)} placeholder={`Enter ${section.singular}`} color="primary" required /></label>
            {activeId === 'entities' && editor?.mode !== 'from-label' && <label className="knowledge-editor-field"><span>Type</span><MaterialSelect value={entityType} onValueChange={setEntityType} ariaLabel="Entity type" className="email-filter-select" options={ENTITY_TYPES.map((type) => ({ value: type, label: type.charAt(0).toUpperCase() + type.slice(1) }))} /></label>}
            {editor?.mode !== 'from-label' && <label className="knowledge-editor-field"><span>Description <small>optional</small></span><Textarea value={description} maxLength={1000} onChange={(event) => setDescription(event.target.value)} placeholder="Add a note to help future classification" color="primary" /></label>}
            {editorError && <div className="inline-error" role="alert">{editorError}</div>}
            <div className="knowledge-dialog-actions"><Button type="button" variant="outline" color="secondary" onClick={() => setEditor(null)}>Cancel</Button><Button type="submit" color="primary" disabled={saveConcept.isPending || assign.isPending || !name.trim()}>{saveConcept.isPending || assign.isPending ? <LoaderCircle size={15} className="spin" /> : <Check size={15} />}{editor?.mode === 'edit' ? 'Save changes' : `Add ${section.singular}`}</Button></div>
          </form>
        </Dialog.Content>
      </Dialog>

      <Dialog open={Boolean(deleteTarget)} onOpenChange={(next) => { const open = typeof next === 'function' ? next(Boolean(deleteTarget)) : next; if (!open) setDeleteTarget(null) }} size="xs">
        <Dialog.Overlay className="knowledge-dialog-overlay" />
        <Dialog.Content className="knowledge-dialog-content">
          <Typography as="h2" type="h4">Remove “{deleteTarget?.name}”?</Typography>
          <p>The {section.singular} is removed from your list and from its emails. The labels grouped into it go back to New discoveries, so you can place them elsewhere. Email content stays in your archive.</p>
          {removeConcept.isError && <div className="inline-error" role="alert">{removeConcept.error.message}</div>}
          <div className="knowledge-dialog-actions"><Button type="button" variant="outline" color="secondary" onClick={() => setDeleteTarget(null)}>Cancel</Button><Button type="button" color="error" disabled={removeConcept.isPending || !deleteTarget} onClick={() => deleteTarget && removeConcept.mutate(deleteTarget)}>{removeConcept.isPending ? <LoaderCircle size={15} className="spin" /> : <Trash2 size={15} />}Remove</Button></div>
        </Dialog.Content>
      </Dialog>
    </div>
  )
}
