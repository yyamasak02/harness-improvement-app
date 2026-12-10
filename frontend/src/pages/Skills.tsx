import {useState} from 'react'
import Markdown from 'react-markdown'
import {api} from '../api'
import {Busy, Card, ErrorBox, LoadingButton} from '../components'
import DiffView from '../DiffView'
import {useAsync} from '../hooks'
import {useI18n} from '../i18n'
import type {Manifest, SkillProposal} from '../types'

type Phase = 'select' | 'generating' | 'review' | 'applied'

const base = (p: string) => p.split(/[\\/]/).pop() ?? p

export default function Skills() {
  const {t} = useI18n()
  const memories = useAsync(() => api.listMemories(), [])
  const [picked, setPicked] = useState<string[]>([])
  const [name, setName] = useState('')
  const [days, setDays] = useState(0)
  const [instruction, setInstruction] = useState('')
  const [phase, setPhase] = useState<Phase>('select')
  const [proposal, setProposal] = useState<SkillProposal | null>(null)
  const [edited, setEdited] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState<string>('')
  const [applied, setApplied] = useState<Manifest[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e))
  const toggle = (p: string) => setPicked((cur) => (cur.includes(p) ? cur.filter((x) => x !== p) : [...cur, p]))

  async function generate() {
    setError(''); setPhase('generating')
    try {
      const p = await api.generateSkill({name, memoryPaths: picked, project: '', days, instruction})
      setProposal(p); setEdited(Object.fromEntries(p.files.map((f) => [f.path, f.content]))); setEditing(''); setPhase('review')
    } catch (e) { fail(e); setPhase('select') }
  }

  async function apply() {
    if (!proposal) return
    setError(''); setBusy(true)
    try {
      setApplied(await api.applySkill(proposal.name, proposal.files.map((f) => ({path: f.path, content: edited[f.path], baseHash: f.baseHash}))))
      setPhase('applied')
    } catch (e) { fail(e) } finally { setBusy(false) }
  }

  const discard = () => { setProposal(null); setEditing(''); setPhase('select'); setError('') }

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('skills.title')}</h2>
      <p className="text-sm text-muted">{t('skills.introBefore')}<code>{t('skills.introPath')}</code>{t('skills.introAfter')}</p>
      <ErrorBox message={error || memories.error} />

      {(phase === 'select' || phase === 'generating') && (
        <Card title={t('skills.step1')}>
          <fieldset disabled={phase === 'generating'}>
            <legend className="mb-1 text-sm">{t('skills.sourceMemories')}</legend>
            <ul className="max-h-48 space-y-1 overflow-auto" aria-label={t('skills.memorySelect')}>
              {memories.data?.map((m) => (
                <li key={m.target.path}>
                  <label className="text-sm">
                    <input type="checkbox" className="mr-2" checked={picked.includes(m.target.path)} onChange={() => toggle(m.target.path)} />
                    {m.project} / {base(m.target.path)}
                  </label>
                </li>
              ))}
              {memories.data?.length === 0 && <li className="text-sm text-muted">{t('common.noMemories')}</li>}
            </ul>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              <label className="text-sm">{t('skills.nameLabel')}
                <input className="mt-1 w-full" value={name} onChange={(e) => setName(e.target.value)} aria-label={t('skills.nameAria')} />
              </label>
              <label className="text-sm">{t('skills.digestUse')}
                <select className="mt-1 w-full" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t('skills.digestPeriod')}>
                  <option value={0}>{t('skills.notUse')}</option>
                  {[7, 30, 90].map((d) => <option key={d} value={d}>{t('common.lastDays', {n: d})}</option>)}
                </select>
              </label>
            </div>
            <label className="mt-3 block text-sm">{t('common.instruction')}
              <textarea className="mt-1 w-full" rows={3} value={instruction} onChange={(e) => setInstruction(e.target.value)} aria-label={t('common.instructionAria')} />
            </label>
          </fieldset>
          <div className="mt-3 flex gap-2">
            <LoadingButton className="btn btn-primary" busy={phase === 'generating'} busyLabel={t('common.generating')} disabled={!name || picked.length === 0} onClick={() => void generate()}>{t('skills.generate')}</LoadingButton>
            {phase === 'generating' && <button className="btn btn-danger-outline" onClick={() => void api.cancelGeneration()}>{t('common.cancel')}</button>}
          </div>
          {phase === 'generating' && <Busy label={t('common.generatingClaude')} />}
        </Card>
      )}

      {phase === 'review' && proposal && (
        <>
          <Card title={t('skills.rationale')}>
            {proposal.rationale ? <div className="prose prose-sm max-w-none text-sm"><Markdown>{proposal.rationale}</Markdown></div> : <p className="text-sm text-muted">{t('common.noRationale')}</p>}
          </Card>
          <p className="break-all text-sm text-muted">{t('skills.dest', {dir: proposal.dir})}</p>
          {proposal.files.map((f) => (
            <Card key={f.path} title={`${f.path}${f.original ? t('skills.updateExisting') : t('skills.newFile')}`}>
              <DiffView original={f.original} proposed={edited[f.path]} editing={editing === f.path} onChange={(v) => setEdited((cur) => ({...cur, [f.path]: v}))} />
              <div className="mt-2 flex gap-2">
                <button className="btn btn-secondary" onClick={() => setEditing(editing === f.path ? '' : f.path)}>{editing === f.path ? t('common.finishEdit') : t('common.editRight')}</button>
                {edited[f.path] !== f.content && <button className="btn btn-secondary" onClick={() => setEdited((cur) => ({...cur, [f.path]: f.content}))}>{t('common.revertAi')}</button>}
              </div>
            </Card>
          ))}
          <div className="flex gap-2">
            <span className="flex-1" />
            <button className="btn btn-secondary" disabled={busy} onClick={discard}>{t('common.discard')}</button>
            <LoadingButton className="btn btn-primary" busy={busy} busyLabel={t('common.applying')} onClick={() => void apply()}>{t('common.apply')}</LoadingButton>
          </div>
        </>
      )}

      {phase === 'applied' && (
        <Card title={t('common.applied')}>
          <p className="text-sm" role="status">{t('skills.appliedBody', {n: applied.length})}<code>{applied.map((m) => m.id).join(', ')}</code>{t('skills.appliedSuffix')}</p>
          <button className="mt-3 btn btn-secondary" onClick={discard}>{t('skills.continue')}</button>
        </Card>
      )}
    </div>
  )
}
