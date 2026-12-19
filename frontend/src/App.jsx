import React, { useEffect, useRef, useState } from 'react'
import { Activity, ArrowDownUp, ArrowLeft, ArrowRight, CheckCircle2, ChevronLeft, ChevronRight,
  CircleAlert, ClipboardCheck, FileCheck2, FileSearch, FileText, Files, FolderOpen,
  LayoutDashboard, LoaderCircle, Plus, RefreshCw, Search, ShieldCheck, UploadCloud, X } from 'lucide-react'
import { api, jsonRequest, statusLabel } from './api'

const STATUSES = ['queued', 'processing', 'completed', 'needs_review', 'failed']
const PAGE_SIZE = 20

function useResource(path, interval = 0) {
  const [state, setState] = useState({ data: null, error: '', loading: true })
  const [nonce, setNonce] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setState(s => ({ ...s, loading: !s.data, error: '' }))
    async function load() {
      try {
        const data = await api(path, { signal: controller.signal })
        if (active) setState({ data, error: '', loading: false })
      } catch (err) {
        if (active && err.name !== 'AbortError') setState(s => ({ ...s, error: err.message, loading: false }))
      }
    }
    load()
    const timer = interval ? setInterval(load, interval) : null
    return () => { active = false; controller.abort(); if (timer) clearInterval(timer) }
  }, [path, interval, nonce])
  return { ...state, reload: () => setNonce(n => n + 1) }
}

function Badge({ status }) {
  return <span className={'badge badge-' + status}><span className="badge-dot" />{statusLabel(status)}</span>
}

function Notice({ error, children }) {
  return <div className={'notice ' + (error ? 'notice-error' : '')} role={error ? 'alert' : 'status'}>
    {error ? <CircleAlert size={17} /> : <CheckCircle2 size={17} />}<span>{children}</span>
  </div>
}

function FileIcon({ name = '' }) {
  const ext = name.split('.').pop().toLowerCase()
  const sheet = ['csv', 'xls', 'xlsx'].includes(ext)
  return <span className={'file-icon ' + (sheet ? 'file-sheet' : '')}><FileText size={20} strokeWidth={1.7} /></span>
}

function UploadDialog({ onClose, onUploaded }) {
  const dialog = useRef(null)
  const input = useRef(null)
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  useEffect(() => {
    const el = dialog.current
    el.showModal()
    return () => { if (el.open) el.close() }
  }, [])
  function addFiles(list) {
    setError('')
    const valid = Array.from(list).filter(f => /\.(pdf|jpe?g|png|tiff?|xlsx|xls|csv)$/i.test(f.name))
    if (valid.length !== list.length) setError('Unsupported files were skipped. Use PDF, JPG, PNG, TIFF, Excel or CSV.')
    setFiles(old => [...old, ...valid])
  }
  async function samples() {
    setBusy(true); setError('')
    try {
      const names = ['invoice-1001.pdf', 'invoice-1001.csv', 'invoice-1002.pdf']
      const loaded = await Promise.all(names.map(async name => {
        const res = await fetch('/samples/' + name)
        if (!res.ok) throw new Error('Could not load sample files')
        return new File([await res.blob()], name)
      }))
      setFiles(old => [...old, ...loaded])
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  async function submit(e) {
    e.preventDefault()
    if (!files.length) return
    setBusy(true); setError('')
    try {
      const body = new FormData()
      files.forEach(file => body.append('files', file))
      const result = await api('/documents/upload', { method: 'POST', body })
      const rejected = result.documents.filter(d => !d.id || d.status === 'failed')
      if (rejected.length) {
        onUploaded()
        setError(rejected.map(d => d.file + ': ' + (d.error || d.status)).join(' · '))
        setFiles([])
      } else { onUploaded(); onClose() }
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <dialog ref={dialog} className="modal" onCancel={onClose} aria-labelledby="upload-title">
    <form onSubmit={submit}>
      <div className="modal-head"><div><div className="eyebrow">DOCUMENT INTAKE</div><h2 id="upload-title">Upload documents</h2></div>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close upload dialog"><X size={19} /></button></div>
      <p className="muted">Add invoices, receipts or spreadsheets for background processing.</p>
      <input ref={input} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
        className="visually-hidden" tabIndex={-1} onChange={e => { addFiles(e.target.files); e.target.value = '' }} />
      <button type="button" className={'dropzone ' + (dragging ? 'dragging' : '')}
        onClick={() => input.current.click()} onDragOver={e => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }}>
        <UploadCloud size={28} /><strong>Choose files or drop them here</strong>
        <span>PDF, JPG, PNG, TIFF, XLSX, XLS, CSV</span>
      </button>
      {files.length > 0 && <ul className="file-list">{files.map((file, i) =>
        <li key={i}><FileIcon name={file.name} /><span>{file.name}</span>
          <button type="button" className="icon-button" aria-label={'Remove ' + file.name}
            onClick={() => setFiles(old => old.filter((_, n) => n !== i))}><X size={16} /></button></li>)}</ul>}
      {error && <Notice error>{error}</Notice>}
      <div className="modal-actions"><button type="button" className="text-button" disabled={busy} onClick={samples}>Add sample files</button>
        <button className="primary" disabled={!files.length || busy}>{busy ? 'Working…' : 'Queue upload'}</button></div>
    </form>
  </dialog>
}

function Stats({ summary }) {
  const s = summary?.statuses || {}
  const stats = [
    ['All documents', summary?.total, Files, 'blue', 'Across your workspace'],
    ['Processing', (s.queued || 0) + (s.processing || 0), Activity, 'violet', 'Queued or running'],
    ['Needs review', s.needs_review || 0, CircleAlert, 'amber', 'Awaiting a reviewer'],
    ['Completed', s.completed || 0, CheckCircle2, 'green', 'Validated documents'],
  ]
  return <div className="stats">{stats.map(([label, count, Icon, tone, caption]) =>
    <div className="stat" key={label}><div className="stat-top"><span>{label}</span><span className={'stat-icon ' + tone}><Icon size={19} /></span></div>
      <strong>{count ?? '—'}</strong><small>{caption}</small></div>)}</div>
}

function DocumentTable({ rows, emptyAction, onOpen }) {
  if (!rows.length) return <div className="empty">
    <div className="empty-art"><FileSearch size={35} strokeWidth={1.4} /></div>
    <h3>No documents found</h3><p>Upload a document or adjust your filters to see results here.</p>
    {emptyAction && <button className="secondary" onClick={emptyAction}><Plus size={16} /> Upload documents</button>}
  </div>
  return <div className="table-scroll"><table><thead><tr><th>Document name</th><th>Status</th><th>Received</th><th><span className="visually-hidden">Open</span></th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}>
      <td><button className="doc-link" onClick={() => onOpen(row.id)}><FileIcon name={row.filename} />
        <span><strong>{row.filename}</strong><small>{row.kind ? row.kind + (row.page ? ' · Page ' + row.page : '') : row.filename.split('.').pop().toUpperCase() + ' document'}</small></span></button></td>
      <td><Badge status={row.status} /></td><td className="date-cell">{row.created_at ? new Date(row.created_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }) : '—'}</td>
      <td><button className="icon-button" aria-label={'Open ' + row.filename} onClick={() => onOpen(row.id)}><ChevronRight size={18} /></button></td>
    </tr>)}</tbody></table></div>
}

function Workspace({ onUpload, onOpen, summary }) {
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(0)
  const params = new URLSearchParams({ limit: PAGE_SIZE, offset: page * PAGE_SIZE })
  if (status) params.set('status', status)
  if (query) params.set('q', query)
  const resource = useResource((query ? '/search?' : '/documents?') + params, 8000)
  const rows = resource.data?.documents || []
  return <>
    <div className="page-heading"><div><div className="eyebrow">OPERATIONS</div><h1>Document workspace</h1>
      <p>Monitor incoming documents and review extracted invoice data.</p></div>
      <button className="primary" onClick={onUpload}><Plus size={18} /> Upload documents</button></div>
    <Stats summary={summary} />
    <section className="panel">
      <div className="panel-heading"><div><h2>Document queue</h2><p>Track processing and open records for review.</p></div>
        <button className="icon-button" onClick={resource.reload} aria-label="Refresh documents"><RefreshCw size={18} /></button></div>
      <div className="toolbar">
        <form className="search-box" onSubmit={e => { e.preventDefault(); setQuery(input.trim()); setPage(0) }}>
          <Search size={18} /><input aria-label="Search documents" placeholder="Search documents…" value={input}
            onChange={e => { setInput(e.target.value); if (!e.target.value) { setQuery(''); setPage(0) } }} />
          <button type="submit" className="search-submit">Search</button>
        </form>
        <label className="select-label"><ArrowDownUp size={16} /><span className="visually-hidden">Filter by status</span>
          <select value={status} onChange={e => { setStatus(e.target.value); setPage(0) }}>
            <option value="">All statuses</option>{STATUSES.map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}
          </select></label>
      </div>
      {resource.error && <Notice error>{resource.error}</Notice>}
      {resource.loading ? <p className="loading">Loading documents…</p> : <DocumentTable rows={rows} onOpen={onOpen} emptyAction={onUpload} />}
      <div className="pagination"><span>{rows.length ? 'Showing ' + (page * PAGE_SIZE + 1) + '–' + (page * PAGE_SIZE + rows.length) : 'No results'}</span>
        <div><button className="icon-button" disabled={!page} aria-label="Previous page" onClick={() => setPage(p => p - 1)}><ChevronLeft size={17} /></button>
          <button className="icon-button" disabled={rows.length < PAGE_SIZE} aria-label="Next page" onClick={() => setPage(p => p + 1)}><ChevronRight size={17} /></button></div></div>
    </section>
  </>
}

function SearchPage({ onOpen }) {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState('keyword')
  const [supplier, setSupplier] = useState('')
  const [currency, setCurrency] = useState('')
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const filters = {}
      if (supplier.trim()) filters.supplier = supplier.trim()
      if (currency.trim()) filters.currency = currency.trim().toUpperCase()
      const data = mode === 'semantic'
        ? await api('/search/semantic', jsonRequest('POST', { query: query.trim(), ...filters }))
        : await api('/search?' + new URLSearchParams({ q: query.trim(), ...filters }))
      setResults(data.documents)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <><div className="page-heading"><div><div className="eyebrow">DISCOVERY</div><h1>Search documents</h1>
    <p>Find invoices by keyword or meaning.</p></div></div>
    <section className="panel padded"><form className="form-grid" onSubmit={submit}>
      <label>Search query<input required maxLength={500} value={query} onChange={e => setQuery(e.target.value)} placeholder="e.g. laptop purchases" /></label>
      <label>Search mode<select value={mode} onChange={e => setMode(e.target.value)}><option value="keyword">Keyword</option><option value="semantic">Semantic</option></select></label>
      <label>Supplier<input value={supplier} onChange={e => setSupplier(e.target.value)} placeholder="Any supplier" /></label>
      <label>Currency<input value={currency} minLength={currency ? 3 : undefined} maxLength={3} onChange={e => setCurrency(e.target.value)} placeholder="Any currency" /></label>
      <div className="full"><button className="primary" disabled={busy || !query.trim()}><Search size={16} /> {busy ? 'Searching…' : 'Search'}</button></div>
    </form>{error && <Notice error>{error}</Notice>}</section>
    {results && <section className="panel"><div className="panel-heading"><div><h2>Search results</h2><p>{results.length} documents returned</p></div></div>
      <DocumentTable rows={results} onOpen={onOpen} /></section>}
  </>
}

function VerifyPage() {
  const { data, error: loadError } = useResource('/documents?limit=100')
  const [left, setLeft] = useState('')
  const [right, setRight] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const docs = (data?.documents || []).filter(d => ['completed', 'needs_review'].includes(d.status))
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try { setResult(await api('/verify', jsonRequest('POST', { left_document_id: left.trim(), right_document_id: right.trim() }))) }
    catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <><div className="page-heading"><div><div className="eyebrow">RECONCILIATION</div><h1>Verify documents</h1>
    <p>Compare a PDF invoice with another PDF or spreadsheet.</p></div></div>
    <section className="panel padded"><form className="form-grid" onSubmit={submit}>
      <label>Source PDF document ID<input required list="pdf-docs" value={left} onChange={e => setLeft(e.target.value)} placeholder="Select or paste an ID" /></label>
      <label>Comparison document ID<input required list="all-docs" value={right} onChange={e => setRight(e.target.value)} placeholder="Select or paste an ID" /></label>
      <datalist id="pdf-docs">{docs.filter(d => /\.pdf$/i.test(d.filename)).map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</datalist>
      <datalist id="all-docs">{docs.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</datalist>
      <div className="full"><button className="primary" disabled={busy || !left || !right || left === right}><ClipboardCheck size={17} /> {busy ? 'Comparing…' : 'Compare documents'}</button></div>
    </form>{loadError && <Notice error>{loadError}</Notice>}{error && <Notice error>{error}</Notice>}</section>
    {result && <section className="panel padded"><h2>{result.result.match ? 'Documents match' : 'Review differences'}</h2>
      <p className="muted">Verification {result.id}</p>
      {result.result.invoices.map((item, i) => <div className="comparison" key={i}>
        <strong>{item.identity?.invoice_number || 'Unidentified invoice'}</strong> <Badge status={item.status} />
        {(item.differences || []).map((d, n) => <p key={n}>{d.field} · {d.reason} · {d.left ?? 'Missing'} / {d.right ?? 'Missing'}</p>)}
      </div>)}</section>}
  </>
}

const FIELDS = [
  ['invoice_number', 'Invoice number'], ['invoice_date', 'Invoice date'], ['supplier_name', 'Supplier'],
  ['customer_name', 'Customer'], ['currency', 'Currency'], ['subtotal', 'Subtotal'], ['tax', 'Tax'],
  ['total', 'Total'], ['discount', 'Discount'], ['charges', 'Charges'],
]

function InvoiceEditor({ invoice, revision, docId, onSaved, onCancel }) {
  const [values, setValues] = useState(() => ({ ...invoice.data, line_items: (invoice.data.line_items || []).map(x => ({ ...x })) }))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  function lineChange(i, field, value) {
    setValues(old => ({ ...old, line_items: old.line_items.map((x, n) => n === i ? { ...x, [field]: value } : x) }))
  }
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const changes = Object.fromEntries(FIELDS.map(([key]) => [key, values[key] === '' ? null : values[key] ?? null]))
      changes.line_items = values.line_items.map(item => Object.fromEntries(
        ['description', 'quantity', 'unit_price', 'amount'].map(k => [k, item[k] === '' ? null : item[k] ?? null])))
      await api('/documents/' + docId + '/invoices/' + invoice.id,
        jsonRequest('PATCH', { expected_revision: revision, changes }))
      onSaved()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <form onSubmit={submit} className="editor">
    <div className="form-grid">{FIELDS.map(([key, label]) => <label key={key}>{label}
      <input type={key === 'invoice_date' ? 'date' : 'text'} value={values[key] ?? ''}
        onChange={e => setValues(old => ({ ...old, [key]: e.target.value }))} /></label>)}</div>
    <h3>Line items</h3>
    {values.line_items.map((item, i) => <div className="line-edit" key={i}>
      {['description', 'quantity', 'unit_price', 'amount'].map(k => <label key={k}>{k.replace('_', ' ')}
        <input value={item[k] ?? ''} onChange={e => lineChange(i, k, e.target.value)} /></label>)}
      <button type="button" className="icon-button" aria-label={'Remove line ' + (i + 1)}
        onClick={() => setValues(old => ({ ...old, line_items: old.line_items.filter((_, n) => n !== i) }))}><X size={16} /></button>
    </div>)}
    <button type="button" className="secondary" onClick={() => setValues(old => ({ ...old, line_items: [...old.line_items, {}] }))}><Plus size={16} /> Add line</button>
    {error && <Notice error>{error}</Notice>}
    <div className="modal-actions"><button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      <button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save correction'}</button></div>
  </form>
}

function DetailPage({ id }) {
  const resource = useResource('/documents/' + encodeURIComponent(id))
  const doc = resource.data
  const [editing, setEditing] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!doc || !['queued', 'processing'].includes(doc.status) && !['queued', 'indexing'].includes(doc.index_status)) return
    const timer = setTimeout(resource.reload, 5000)
    return () => clearTimeout(timer)
  }, [doc]) // Poll only while work is active.
  async function action(kind) {
    setBusy(true); setError(''); setMessage('')
    try {
      await api('/documents/' + id + '/' + kind, { method: 'POST' })
      setMessage(kind === 'reprocess' ? 'Reprocessing requested.' : 'Indexing requested.')
      setEditing(''); resource.reload()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return <>
    <a className="back-link" href="#/workspace"><ArrowLeft size={16} /> Back to workspace</a>
    {resource.error && <Notice error>{resource.error}</Notice>}
    {!doc && <p className="loading">Loading document…</p>}
    {doc && <>
      <div className="page-heading"><div><div className="eyebrow">DOCUMENT DETAILS</div><h1 className="break">{doc.filename}</h1>
        <p>Document ID · <span className="document-id">{doc.id}</span></p></div><Badge status={doc.status} /></div>
      <div className="detail-actions"><a className="secondary" href={'/api/documents/' + id + '/file'} target="_blank" rel="noreferrer"><FolderOpen size={16} /> Open original</a>
        <button className="secondary" disabled={busy} onClick={() => action('reprocess')}><RefreshCw size={16} /> Reprocess</button>
        <button className="secondary" disabled={busy || !['completed', 'needs_review'].includes(doc.status)} onClick={() => action('reindex')}>Reindex</button>
        <span className="muted">Search index · {statusLabel(doc.index_status)}</span></div>
      {message && <Notice>{message}</Notice>}{(error || doc.error || doc.index_error) && <Notice error>{error || doc.error || doc.index_error}</Notice>}
      {doc.invoices.map((invoice, i) => <section className="panel padded" key={invoice.id}>
        <div className="panel-heading flush"><div><h2>Invoice {invoice.data.invoice_number || i + 1}</h2>
          <p>{invoice.data.supplier_name || 'Supplier not identified'}</p></div>
          {editing !== invoice.id && <button className="secondary" disabled={!['completed', 'needs_review'].includes(doc.status)}
            onClick={() => setEditing(invoice.id)}>Edit values</button>}</div>
        {invoice.validation_errors.length > 0 && <div className="issues"><strong>Validation issues</strong>
          <ul>{invoice.validation_errors.map((issue, n) => <li key={n}>{issue.field} · {issue.message}</li>)}</ul></div>}
        {editing === invoice.id ? <InvoiceEditor key={invoice.id + doc.revision} invoice={invoice} revision={doc.revision} docId={id}
          onCancel={() => setEditing('')} onSaved={() => { setEditing(''); setMessage('Correction saved.'); resource.reload() }} /> :
          <><dl className="field-grid">{FIELDS.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{invoice.data[key] ?? '—'}</dd></div>)}</dl>
            {invoice.data.line_items?.length > 0 && <div className="line-summary"><h3>Line items</h3>
              {invoice.data.line_items.map((item, n) => <p key={n}>{item.description || 'Unnamed item'} · {item.quantity ?? '—'} × {item.unit_price ?? '—'} · {item.amount ?? '—'}</p>)}</div>}</>}
      </section>)}
      <section className="panel padded"><h2>Processing history</h2>
        <ol className="history">{doc.history.map((h, i) => <li key={i}><span>{statusLabel(h.event)}</span><small>{new Date(h.created_at).toLocaleString()}</small></li>)}</ol>
        <details><summary>Extracted text</summary><pre>{doc.extracted_text || 'No text available yet.'}</pre></details></section>
    </>}
  </>
}

function currentRoute() { return window.location.hash.replace(/^#\/?/, '') || 'workspace' }
function decodeId(value) { try { return decodeURIComponent(value) } catch { return value } }

export default function App() {
  const [route, setRoute] = useState(currentRoute)
  const [upload, setUpload] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const summary = useResource('/dashboard/summary', 8000)
  useEffect(() => {
    const handler = () => { setRoute(currentRoute()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', handler)
    return () => window.removeEventListener('hashchange', handler)
  }, [])
  const section = route.startsWith('documents/') ? 'workspace' : route
  const nav = [['workspace', 'Workspace', LayoutDashboard], ['search', 'Search', Search], ['verify', 'Verification', ShieldCheck]]
  function open(id) { window.location.hash = '/documents/' + encodeURIComponent(id) }
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><FileCheck2 size={25} strokeWidth={1.8} /></span>
        <div><strong>Document Intelligence</strong><small>Operations console</small></div></div>
      <div className="nav-caption">WORKSPACE</div>
      <nav aria-label="Main navigation">{nav.map(([key, label, Icon]) => <a key={key} href={'#/' + key}
        className={section === key ? 'nav-active' : ''} aria-current={section === key ? 'page' : undefined}><Icon size={19} />{label}</a>)}</nav>
      <div className="sidebar-footer"><span className="footer-mark"><FileText size={18} /></span><div><strong>Invoice processing</strong><small>Review workspace</small></div></div>
    </aside>
    <div className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>Console</span><ChevronRight size={15} /><strong>{section === 'search' ? 'Search' : section === 'verify' ? 'Verification' : 'Workspace'}</strong></div>
        <div className={'connection ' + (summary.error ? 'offline' : '')}><span />{summary.error ? 'API unavailable' : summary.data ? 'API connected' : 'Connecting'}</div></header>
      <main className="content">
        {summary.error && <Notice error>Cannot reach the API. Check the backend and refresh.</Notice>}
        {route.startsWith('documents/') ? <DetailPage key={route} id={decodeId(route.slice(10))} /> :
          route === 'search' ? <SearchPage onOpen={open} /> : route === 'verify' ? <VerifyPage /> :
          <Workspace key={refresh} onUpload={() => setUpload(true)} onOpen={open} summary={summary.data} />}
      </main>
    </div>
    {upload && <UploadDialog onClose={() => setUpload(false)} onUploaded={() => { setRefresh(n => n + 1); summary.reload() }} />}
  </div>
}
