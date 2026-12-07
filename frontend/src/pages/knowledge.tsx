import { BookOpen, Search } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { type Hit, type Mode, type SearchResult, type System, request, useWorkspace } from '../api';
import { Badge, Empty, Failure, format, Load, methodLabel, Page, Panel, serviceLabel, services } from '../ui';

export function KnowledgeBase() {
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<Mode>('hybrid');
  const [service, setService] = useState('');
  const [topic, setTopic] = useState('');
  const [result, setResult] = useState<SearchResult>();
  const [selection, select] = useState<Hit>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<AbortController | null>(null);
  const { system } = useWorkspace();
  useEffect(() => () => pending.current?.abort(), []);

  async function search(event: FormEvent) {
    event.preventDefault();
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true); setError('');
    try {
      const data = await request<SearchResult>('/api/ai/knowledge/search', AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        { query: query.trim(), mode, k: 8, ...(service ? { service } : {}), ...(topic ? { tag: topic } : {}) });
      if (controller.signal.aborted) return;
      setResult(data); select(data.hits[0]);
    } catch (problem) {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : 'Search failed');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <Page title="Knowledge base" description="Search the IncidentIQ runbook catalog." action={<Badge tone={system.data?.knowledge?.ready ? 'good' : 'neutral'}>
    {system.error || !system.data?.knowledge ? 'Retrieval status unavailable' : system.data.knowledge.ready ? 'Embeddings ready' : 'Keyword-only available'}</Badge>}>
    <form className="search-panel panel" onSubmit={(event) => void search(event)}>
      <label className="field search-field"><span className="sr-only">Search runbooks</span><Search size={19}/><input placeholder="Search runbooks, e.g. PostgreSQL query failure" minLength={2} maxLength={360} required value={query} onChange={(event) => setQuery(event.target.value)}/></label>
      <button className="button primary" disabled={busy || query.trim().length < 2}>Search</button>
      <div className="filters">
        <label className="field inline">Retrieval<select value={mode} onChange={(event) => setMode(event.target.value as Mode)}><option value="hybrid">Hybrid</option><option value="keyword">BM25 keyword</option><option value="semantic">Semantic</option></select></label>
        <label className="field inline">Service<select value={service} onChange={(event) => setService(event.target.value)}><option value="">All</option>{[...services, 'postgres'].map((name) => <option key={name} value={name}>{serviceLabel(name)}</option>)}</select></label>
        <label className="field inline">Topic<select value={topic} onChange={(event) => setTopic(event.target.value)}><option value="">All topics</option>{system.data?.knowledge?.topics.map((tag) => <option key={tag}>{tag}</option>)}</select></label>
      </div>
    </form>
    {error && <Failure message={error}/>}
    {busy && <Load/>}
    {result && !busy ? <>
      <div className="context-bar"><Badge tone="info">{result.mode === 'hybrid' ? 'Hybrid retrieval' : methodLabel(result.mode)}</Badge><span>{result.hits.length} results</span><code>Index {result.index_version}</code>
      {result.fallback && <span className="warning-text">{result.fallback}</span>}</div>
      <div className="detail-grid knowledge-grid">
        <Panel title="Search results">{result.hits.length ? <ul className="knowledge-results">{result.hits.map((item) => <li key={item.chunk_id}><button aria-pressed={selection?.chunk_id === item.chunk_id} onClick={() => select(item)}>
          <BookOpen size={17}/><span><strong>{item.document.title}</strong><small>{item.document.id} · v{item.document.version}</small></span><span>{format(item.score, 3)}</span></button></li>)}</ul> : <Empty>No runbooks match these filters.</Empty>}</Panel>
        <Panel title={selection?.document.title ?? 'Runbook details'} description={selection ? `${selection.document.id} · version ${selection.document.version}` : undefined}>
          {selection ? <div className="panel-body stack"><p>{selection.document.source}</p><h4>Retrieved excerpt</h4><blockquote>{selection.excerpt}</blockquote><code>{selection.chunk_id}</code>
            <h4>Runbook</h4><p>{selection.document.body}</p><h4>Manual action</h4><p>{selection.document.action}</p><h4>Recovery verification</h4><p>{selection.document.recovery}</p></div>
            : <Empty>Select a runbook to inspect its source.</Empty>}
        </Panel>
      </div>
    </> : !busy && <Panel title="Runbook search"><Empty>Enter a question or search terms to find runbooks.</Empty></Panel>}
  </Page>;
}
