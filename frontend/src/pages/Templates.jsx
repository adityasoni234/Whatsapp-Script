import { useMemo, useRef, useState } from 'react'
import { FileText, ImagePlus, Plus, Save, Trash2, X } from 'lucide-react'
import AuthImage from '../components/AuthImage.jsx'
import { api } from '../services/api.js'
import { useApi } from '../hooks/useLive.jsx'
import { Alert, Empty, Field, PageHeader, useToast } from '../components/ui.jsx'
import { VARIABLES, renderPreview, templateProblems } from '../utils/template.js'

const STARTER = 'Hello {{name}},\n\nWe are excited to invite you to our upcoming event.\n\nWe look forward to seeing you! 🎉'

export default function Templates() {
  const toast = useToast()
  const { data: templates, reload } = useApi(() => api.get('/templates'), [])
  const { data: contacts } = useApi(() => api.get('/contacts?status=eligible&page_size=50'), [])
  const [current, setCurrent] = useState({ id: null, name: '', body: STARTER, image_file: null })
  const fileRef = useRef(null)
  const [contactId, setContactId] = useState('')
  const area = useRef(null)

  const contact = contacts?.items.find((c) => String(c.id) === contactId)
  const values = useMemo(() => contact
    ? { name: contact.name, first_name: (contact.name || '').split(' ')[0], phone: contact.phone_e164 }
    : { name: 'Asha Verma', first_name: 'Asha', phone: '+919876543210' }, [contact])
  const problems = templateProblems(current.body)
  const prev = renderPreview(current.body, values)

  function insert(v) {
    const el = area.current
    const tag = `{{${v}}}`
    const s = el?.selectionStart ?? current.body.length, e = el?.selectionEnd ?? s
    const body = current.body.slice(0, s) + tag + current.body.slice(e)
    setCurrent({ ...current, body })
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(s + tag.length, s + tag.length) })
  }

  async function save() {
    try {
      const payload = { name: current.name.trim(), body: current.body }
      const t = current.id ? await api.put(`/templates/${current.id}`, payload) : await api.post('/templates', payload)
      setCurrent({ id: t.id, name: t.name, body: t.body, image_file: t.image_file })
      toast('Template saved'); reload()
    } catch (e) { toast(e.message, 'red') }
  }
  async function uploadImage(file) {
    if (!file) return
    try {
      const form = new FormData(); form.append('file', file)
      const t = await api.upload(`/templates/${current.id}/image`, form)
      setCurrent((c) => ({ ...c, image_file: t.image_file })); toast('Image attached'); reload()
    } catch (e) { toast(e.message, 'red') }
    if (fileRef.current) fileRef.current.value = ''
  }
  async function removeImage() {
    try { await api.del(`/templates/${current.id}/image`); setCurrent((c) => ({ ...c, image_file: null })); reload() } catch (e) { toast(e.message, 'red') }
  }
  async function remove() {
    if (!window.confirm('Delete this template? Past campaigns keep their own copy.')) return
    try { await api.del(`/templates/${current.id}`); setCurrent({ id: null, name: '', body: STARTER, image_file: null }); reload() } catch (e) { toast(e.message, 'red') }
  }

  return (
    <>
      <PageHeader title="Message Templates" subtitle="Write a message once and personalise it with variables. Unresolved variables block a campaign before anything is sent."
        actions={<button className="btn-secondary" onClick={() => setCurrent({ id: null, name: '', body: '', image_file: null })}><Plus size={16} />New template</button>} />

      <div className="grid gap-6 lg:grid-cols-[240px_minmax(0,1fr)_minmax(0,1fr)]">
        <div className="card self-start overflow-hidden">
          <div className="border-b border-slate-100 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Saved templates</div>
          {!templates?.length ? <Empty icon={FileText} title="None yet">Save your first template.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {templates.map((t) => (
                <li key={t.id}><button onClick={() => setCurrent({ id: t.id, name: t.name, body: t.body, image_file: t.image_file })} className={`block w-full px-4 py-3 text-left text-sm hover:bg-slate-50 ${current.id === t.id ? 'bg-brand-50 font-medium text-brand-700' : ''}`}>{t.name}</button></li>
              ))}
            </ul>
          )}
        </div>

        <div className="card p-5">
          <Field label="Template name"><input className="input" value={current.name} onChange={(e) => setCurrent({ ...current, name: e.target.value })} placeholder="e.g. Event invitation" /></Field>
          <div className="mt-4">
            <span className="label">Insert variable</span>
            <div className="flex flex-wrap gap-1.5">
              {VARIABLES.map((v) => <button key={v} className="rounded-lg bg-slate-100 px-2 py-1 font-mono text-xs text-slate-700 hover:bg-brand-50 hover:text-brand-700" onClick={() => insert(v)}>{`{{${v}}}`}</button>)}
            </div>
          </div>
          <div className="mt-4">
            <Field label="Message"><textarea ref={area} className="input min-h-[240px] font-sans leading-relaxed" value={current.body} onChange={(e) => setCurrent({ ...current, body: e.target.value })} /></Field>
            <div className="mt-1 flex justify-between text-xs text-slate-400"><span>Emoji and line breaks are supported.</span><span className="tabular-nums">{current.body.length} / 4000</span></div>
          </div>
          <div className="mt-4 rounded-xl border border-dashed border-slate-200 p-3">
            <span className="label">Image (optional)</span>
            {!current.id ? <p className="text-sm text-slate-500">Save the template first, then attach an image. The message text is sent as the image’s caption.</p> : current.image_file ? (
              <div className="flex items-center gap-3">
                <AuthImage path={`/templates/${current.id}/image`} version={current.image_file} className="h-16 w-16 rounded-lg object-cover ring-1 ring-slate-200" />
                <div className="flex-1 text-sm text-slate-600">Sent with every message in campaigns using this template.</div>
                <button className="btn-secondary" onClick={removeImage}><X size={14} />Remove</button>
              </div>
            ) : (
              <div className="flex items-center gap-3">
                <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => uploadImage(e.target.files?.[0])} />
                <button className="btn-secondary" onClick={() => fileRef.current?.click()}><ImagePlus size={16} />Attach image</button>
                <span className="text-xs text-slate-400">JPG, PNG or WebP · max 5 MB · caption ≤ 1000 characters</span>
              </div>
            )}
          </div>
          {problems.length > 0 && <div className="mt-3"><Alert tone="red" title="Fix before saving">{problems.join('. ')}</Alert></div>}
          <div className="mt-4 flex gap-2">
            <button className="btn-primary" disabled={!current.name.trim() || problems.length > 0} onClick={save}><Save size={16} />{current.id ? 'Update template' : 'Save template'}</button>
            {current.id && <button className="btn-secondary !text-red-600" onClick={remove}><Trash2 size={16} />Delete</button>}
          </div>
        </div>

        <div className="card self-start p-5">
          <Field label="Preview for">
            <select className="input" value={contactId} onChange={(e) => setContactId(e.target.value)}>
              <option value="">Sample contact</option>
              {contacts?.items.map((c) => <option key={c.id} value={c.id}>{c.name || c.phone_e164}</option>)}
            </select>
          </Field>
          <div className="mt-4 rounded-2xl bg-[#e7f5dc] p-4 text-sm leading-relaxed text-slate-800 shadow-inner">
            {current.id && current.image_file && <AuthImage path={`/templates/${current.id}/image`} version={current.image_file} className="mb-2 max-h-48 w-full rounded-xl object-cover" />}
            <div className="whitespace-pre-wrap break-words">{prev.text || <span className="text-slate-400">Your message appears here…</span>}</div>
          </div>
          <div className="mt-2 flex justify-between text-xs text-slate-500"><span>{prev.text.length} characters</span></div>
          {(prev.empty.length > 0 || prev.unknown.length > 0) && (
            <div className="mt-3"><Alert tone="amber" title="Unresolved variables">
              {prev.unknown.length > 0 && <>Unknown: {prev.unknown.map((v) => `{{${v}}}`).join(', ')}. </>}
              {prev.empty.length > 0 && <>No value for {prev.empty.map((v) => `{{${v}}}`).join(', ')}{contact ? ' on this contact — they would be skipped.' : '.'}</>}
            </Alert></div>
          )}
        </div>
      </div>
    </>
  )
}
