import { useMemo, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Card, Chip, Dialog, Input, Textarea, Typography } from '@material-tailwind/react'
import { Check, CircleAlert, FileType2, Layers3, Lightbulb, LoaderCircle, Merge, Pencil, Plus, Search, Sparkles, Tags, Trash2, Users, X } from 'lucide-react'
import { api, type KnowledgeConceptSection } from '../services/api'
import type { KnowledgeCandidate, KnowledgeConcept } from '../types/dashboard'

const candidateTypes = ['main_category', 'entity', 'keyword', 'document_type']
const sections: { id: KnowledgeConceptSection; label: string; singular: string; icon: typeof Layers3 }[] = [
  { id: 'categories', label: 'Categories', singular: 'category', icon: Layers3 },
  { id: 'keywords', label: 'Keywords', singular: 'keyword', icon: Tags },
  { id: 'documents', label: 'Document types', singular: 'document type', icon: FileType2 },
]

interface ConceptEditor {
  section: KnowledgeConceptSection
  concept?: KnowledgeConcept
}

function confidence(value: number | null) {
  return value === null ? 'Needs review' : `${Math.round(value * 100)}% confidence`
}

function formatType(value: string) {
  return value.replaceAll('_', ' ')
}

export function KnowledgePage() {
  const queryClient = useQueryClient()
  const [typeFilter, setTypeFilter] = useState('all')
  const [activeSection, setActiveSection] = useState<KnowledgeConceptSection>('categories')
  const [search, setSearch] = useState('')
  const [editor, setEditor] = useState<ConceptEditor | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<{ section: KnowledgeConceptSection; concept: KnowledgeConcept } | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [notice, setNotice] = useState('')

  const summary = useQuery({ queryKey: ['knowledge-summary'], queryFn: ({ signal }) => api.knowledgeSummary(signal) })
  const candidates = useQuery({ queryKey: ['knowledge-candidates'], queryFn: ({ signal }) => api.knowledgeCandidates(signal) })
  const concepts = useQuery({ queryKey: ['knowledge-concepts'], queryFn: ({ signal }) => api.knowledgeConcepts(signal) })

  const refreshKnowledge = () => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge-summary'] })
    void queryClient.invalidateQueries({ queryKey: ['knowledge-candidates'] })
    void queryClient.invalidateQueries({ queryKey: ['knowledge-concepts'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    void queryClient.invalidateQueries({ queryKey: ['explorer'] })
    void queryClient.invalidateQueries({ queryKey: ['emails'] })
    void queryClient.invalidateQueries({ queryKey: ['email'] })
  }

  const review = useMutation({
    mutationFn: ({ candidate, decision }: { candidate: KnowledgeCandidate; decision: 'create' | 'merge' | 'reject' }) =>
      api.reviewCandidate(candidate.id, decision),
    onSuccess: () => refreshKnowledge(),
  })

  const saveConcept = useMutation({
    mutationFn: ({ target, value, detail }: { target: ConceptEditor; value: string; detail: string }) =>
      target.concept
        ? api.updateKnowledgeConcept(target.section, target.concept.id, { name: value, description: detail || null })
        : api.createKnowledgeConcept(target.section, { name: value, description: detail || null }),
    onSuccess: (concept, variables) => {
      setNotice(`${variables.target.concept ? 'Updated' : 'Added'} “${concept.name}”.`)
      setEditor(null)
      refreshKnowledge()
    },
  })

  const removeConcept = useMutation({
    mutationFn: ({ section, concept }: { section: KnowledgeConceptSection; concept: KnowledgeConcept }) =>
      api.deleteKnowledgeConcept(section, concept.id),
    onSuccess: (result, variables) => {
      setNotice(`Removed “${variables.concept.name}” from ${result.affected_emails.toLocaleString()} related emails.`)
      setDeleteTarget(null)
      refreshKnowledge()
    },
  })

  const pending = candidates.data ?? []
  const filteredCandidates = typeFilter === 'all'
    ? pending
    : pending.filter((candidate) => candidate.concept_type === typeFilter)
  const currentSection = sections.find((section) => section.id === activeSection)!
  const conceptRows = useMemo(() => {
    const all = concepts.data?.[activeSection] ?? []
    const query = search.trim().toLocaleLowerCase()
    return query ? all.filter((concept) => `${concept.name} ${concept.description ?? ''}`.toLocaleLowerCase().includes(query)) : all
  }, [activeSection, concepts.data, search])

  const openEditor = (section: KnowledgeConceptSection, concept?: KnowledgeConcept) => {
    setNotice('')
    setName(concept?.name ?? '')
    setDescription(concept?.description ?? '')
    setEditor({ section, concept })
    saveConcept.reset()
  }

  const submitConcept = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!editor || !name.trim()) return
    saveConcept.mutate({ target: editor, value: name.trim(), detail: description.trim() })
  }

  const totals = summary.data
  const SectionIcon = currentSection.icon

  return (
    <div className="knowledge-page">
      <div className="knowledge-heading">
        <div>
          <span className="eyebrow"><span className="eyebrow-mark" /> A PERSONAL, GROWING TAXONOMY</span>
          <Typography as="h1" type="h1" className="knowledge-title">Knowledge center</Typography>
          <p>Manage the categories, keywords, and document types connected to your email.</p>
        </div>
        <Chip color="primary" variant="outline" className="knowledge-review-badge">
          <Lightbulb size={15} /><b>{totals?.pending_review_count ?? pending.length}</b><span>awaiting review</span>
        </Chip>
      </div>

      {summary.isError && <div className="inline-error" role="alert">Could not load knowledge statistics. Check that the API is running.</div>}
      {candidates.isError && <div className="inline-error" role="alert">Could not load knowledge candidates.</div>}
      {concepts.isError && <div className="inline-error" role="alert">Could not load the concepts. Check that the API is running.</div>}
      {notice && <div className="knowledge-notice" role="status">{notice}<Button aria-label="Dismiss message" onClick={() => setNotice('')}><X size={14} /></Button></div>}

      <section className="knowledge-count-grid" aria-label="Knowledge base counts">
        <Card className="knowledge-count-card"><Card.Body><span className="knowledge-count-icon knowledge-purple"><Layers3 size={17} /></span><div><small>Categories</small><b>{totals?.category_count ?? '—'}</b></div></Card.Body></Card>
        <Card className="knowledge-count-card"><Card.Body><span className="knowledge-count-icon knowledge-blue"><Users size={17} /></span><div><small>Entities</small><b>{totals?.entity_count ?? '—'}</b></div></Card.Body></Card>
        <Card className="knowledge-count-card"><Card.Body><span className="knowledge-count-icon knowledge-green"><Tags size={17} /></span><div><small>Keywords</small><b>{totals?.keyword_count ?? '—'}</b></div></Card.Body></Card>
        <Card className="knowledge-count-card"><Card.Body><span className="knowledge-count-icon knowledge-amber"><FileType2 size={17} /></span><div><small>Document types</small><b>{totals?.document_type_count ?? '—'}</b></div></Card.Body></Card>
      </section>

      <Card className="knowledge-panel">
        <Card.Body>
          <div className="knowledge-panel-heading"><div className="knowledge-panel-icon"><Sparkles size={17} /></div><div><Typography as="h2" type="h3">Your concepts</Typography><p>Add, rename, or remove concepts. Renaming updates connected emails; removing a concept clears it from related emails.</p></div></div>
          <div className="knowledge-concept-toolbar">
            <div className="knowledge-section-tabs" aria-label="Knowledge concept groups">
              {sections.map((section) => {
                const Icon = section.icon
                const count = concepts.data?.[section.id]?.length ?? 0
                return <Button key={section.id} type="button" variant={activeSection === section.id ? 'solid' : 'outline'} color={activeSection === section.id ? 'primary' : 'secondary'} size="sm" className="knowledge-section-tab" aria-pressed={activeSection === section.id} onClick={() => { setActiveSection(section.id); setSearch('') }}><Icon size={14} />{section.label}<span>{count}</span></Button>
              })}
            </div>
            <Button type="button" color="primary" className="knowledge-add-button" onClick={() => openEditor(activeSection)}><Plus size={15} /> Add {currentSection.singular}</Button>
          </div>
          <div className="knowledge-concept-search"><Search size={15} /><Input aria-label={`Search ${currentSection.label.toLowerCase()}`} type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={`Search ${currentSection.label.toLowerCase()}…`} color="primary" /></div>
          {concepts.isPending ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading concepts…</div>
          ) : conceptRows.length === 0 ? (
            <div className="knowledge-empty"><span><SectionIcon size={18} /></span><b>{search ? 'No matching concepts' : `No ${currentSection.label.toLowerCase()} yet`}</b><small>{search ? 'Try a different search.' : 'Add a concept manually or approve an AI discovery below.'}</small></div>
          ) : (
            <div className="knowledge-concept-list">
              {conceptRows.map((concept) => (
                <Card key={concept.id} className="knowledge-concept-row">
                  <Card.Body>
                    <div className="knowledge-concept-copy"><div><Typography as="h3" type="h6">{concept.name}</Typography>{concept.description && <p>{concept.description}</p>}</div><Chip color="secondary" variant="outline" className="knowledge-usage-chip">{concept.email_count.toLocaleString()} emails</Chip></div>
                    <div className="knowledge-concept-actions">
                      <Button type="button" variant="outline" color="secondary" size="sm" onClick={() => openEditor(activeSection, concept)}><Pencil size={13} /> Edit</Button>
                      <Button type="button" variant="outline" color="error" size="sm" onClick={() => { setNotice(''); setDeleteTarget({ section: activeSection, concept }); removeConcept.reset() }}><Trash2 size={13} /> Remove</Button>
                    </div>
                  </Card.Body>
                </Card>
              ))}
            </div>
          )}
        </Card.Body>
      </Card>

      <Card className="knowledge-panel">
        <Card.Body>
          <div className="knowledge-panel-heading"><div className="knowledge-panel-icon"><Sparkles size={17} /></div><div><Typography as="h2" type="h3">New discoveries</Typography><p>Review AI suggestions. Approve, merge with an existing concept, or reject.</p></div><Chip color="secondary" variant="outline" className="knowledge-total">{(totals?.pending_review_count ?? pending.length).toLocaleString()} pending</Chip></div>
          {review.isError && <div className="inline-error" role="alert">{review.error.message}</div>}
          {candidates.isPending ? (
            <div className="knowledge-loading"><LoaderCircle size={18} className="spin" /> Loading candidates…</div>
          ) : pending.length === 0 ? (
            <div className="knowledge-empty"><span><Check size={18} /></span><b>No concepts need review</b><small>New discoveries will appear here when the AI processing pipeline finds them.</small></div>
          ) : (
            <>
              <div className="knowledge-filter-row">
                <div className="knowledge-section-tabs" aria-label="Filter discoveries by type">
                  {[{ id: 'all', label: 'All types' }, ...candidateTypes.map((type) => ({ id: type, label: formatType(type) }))].map((item) => <Button key={item.id} type="button" size="sm" variant={typeFilter === item.id ? 'solid' : 'outline'} color={typeFilter === item.id ? 'primary' : 'secondary'} aria-pressed={typeFilter === item.id} onClick={() => setTypeFilter(item.id)}>{item.label}</Button>)}
                </div>
                <span className="knowledge-filter-count">Showing {filteredCandidates.length.toLocaleString()} of {pending.length.toLocaleString()}</span>
              </div>
              {filteredCandidates.length === 0 ? (
                <div className="knowledge-empty knowledge-filter-empty"><span><Tags size={18} /></span><b>No pending discoveries of this type</b><small>Choose another type or show all discoveries.</small><Button variant="ghost" color="primary" size="sm" onClick={() => setTypeFilter('all')}>Show all types</Button></div>
              ) : <div className="candidate-list">
                {filteredCandidates.map((candidate) => (
                  <Card className="candidate-card" key={candidate.id}>
                    <Card.Body>
                      <div className="candidate-topline"><Chip color="primary" variant="outline" className="candidate-type">{formatType(candidate.concept_type)}</Chip><span className="candidate-confidence">{confidence(candidate.confidence)}</span><span className="candidate-date">{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(candidate.created_at))}</span></div>
                      <Typography as="h3" type="h5">{candidate.candidate_name}</Typography>
                      <p>{candidate.description || candidate.evidence || 'No description was provided.'}</p>
                      {candidate.evidence && candidate.description && <div className="candidate-evidence">Evidence: {candidate.evidence}</div>}
                      <div className="candidate-actions">
                        <Button color="primary" size="sm" onClick={() => review.mutate({ candidate, decision: 'create' })} disabled={review.isPending}><Check size={13} /> Approve as new</Button>
                        {candidate.proposed_match_id && <Button variant="outline" color="secondary" size="sm" onClick={() => review.mutate({ candidate, decision: 'merge' })} disabled={review.isPending}><Merge size={13} /> Merge with suggestion</Button>}
                        <Button variant="ghost" color="error" size="sm" onClick={() => review.mutate({ candidate, decision: 'reject' })} disabled={review.isPending}><X size={14} /> Reject</Button>
                      </div>
                    </Card.Body>
                  </Card>
                ))}
              </div>}
            </>
          )}
          <div className="knowledge-safety-note"><CircleAlert size={14} /><span>New categories always require approval. User edits are recorded in knowledge history.</span></div>
        </Card.Body>
      </Card>

      <Dialog open={Boolean(editor)} onOpenChange={(next) => { const open = typeof next === 'function' ? next(Boolean(editor)) : next; if (!open) setEditor(null) }} size="sm">
        <Dialog.Overlay className="knowledge-dialog-overlay" />
        <Dialog.Content className="knowledge-dialog-content">
          <form onSubmit={submitConcept}>
            <Typography as="h2" type="h4">{editor?.concept ? `Edit ${currentSection.singular}` : `Add ${currentSection.singular}`}</Typography>
            <label className="knowledge-editor-field"><span>Name</span><Input autoFocus value={name} maxLength={editor?.section === 'documents' ? 120 : 100} onChange={(event) => setName(event.target.value)} placeholder={`Enter ${currentSection.singular}`} color="primary" required /></label>
            <label className="knowledge-editor-field"><span>Description <small>optional</small></span><Textarea value={description} maxLength={1000} onChange={(event) => setDescription(event.target.value)} placeholder="Add a note to help future classification" color="primary" /></label>
            {saveConcept.isError && <div className="inline-error" role="alert">{saveConcept.error.message}</div>}
            <div className="knowledge-dialog-actions"><Button type="button" variant="outline" color="secondary" onClick={() => setEditor(null)}>Cancel</Button><Button type="submit" color="primary" disabled={saveConcept.isPending || !name.trim()}>{saveConcept.isPending ? <LoaderCircle size={15} className="spin" /> : <Check size={15} />}{editor?.concept ? 'Save changes' : 'Add concept'}</Button></div>
          </form>
        </Dialog.Content>
      </Dialog>

      <Dialog open={Boolean(deleteTarget)} onOpenChange={(next) => { const open = typeof next === 'function' ? next(Boolean(deleteTarget)) : next; if (!open) setDeleteTarget(null) }} size="xs">
        <Dialog.Overlay className="knowledge-dialog-overlay" />
        <Dialog.Content className="knowledge-dialog-content">
          <Typography as="h2" type="h4">Remove “{deleteTarget?.concept.name}”?</Typography>
          <p>This removes the concept from the knowledge list and clears it from every email linked to it. Email content stays in your archive.</p>
          {removeConcept.isError && <div className="inline-error" role="alert">{removeConcept.error.message}</div>}
          <div className="knowledge-dialog-actions"><Button type="button" variant="outline" color="secondary" onClick={() => setDeleteTarget(null)}>Cancel</Button><Button type="button" color="error" disabled={removeConcept.isPending || !deleteTarget} onClick={() => deleteTarget && removeConcept.mutate(deleteTarget)}>{removeConcept.isPending ? <LoaderCircle size={15} className="spin" /> : <Trash2 size={15} />}Remove</Button></div>
        </Dialog.Content>
      </Dialog>
    </div>
  )
}
