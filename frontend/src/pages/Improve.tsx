import {useMemo, useState} from 'react'
import Markdown from 'react-markdown'
import {api} from '../api'
import {Busy, Card, ErrorBox, Loading, LoadingButton} from '../components'
import DiffView from '../DiffView'
import {isUnder} from '../paths'
import {useAsync} from '../hooks'
import {useI18n} from '../i18n'
import type {Manifest, Proposal, Target, TargetContent} from '../types'

type Phase = 'select' | 'generating' | 'review' | 'applied'

export default function Improve() {
  const {t} = useI18n()
  const targets = useAsync(() => api.listTargets(), [])
  const projects = useAsync(() => api.listProjects(), [])
  const auto = useAsync(() => api.autoSuggestion(), [])
  const [autoHidden, setAutoHidden] = useState(false)
  const [path, setPath] = useState('')
  const [days, setDays] = useState(30)
  const [instruction, setInstruction] = useState('')
  const [current, setCurrent] = useState<TargetContent | null>(null)
  const [digest, setDigest] = useState('')
  const [phase, setPhase] = useState<Phase>('select')
  const [proposal, setProposal] = useState<Proposal | null>(null)
  const [edited, setEdited] = useState('')
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState('')
  const [applied, setApplied] = useState<Manifest | null>(null)
  const [digestBusy, setDigestBusy] = useState(false)
  const [applyBusy, setApplyBusy] = useState(false)
  const [dismissBusy, setDismissBusy] = useState(false)

  const target: Target | undefined = targets.data?.find((t) => t.path === path)
  const project = useMemo(() => {
    if (!target || target.kind === 'global') return ''
    const hit = projects.data?.find((p) => isUnder(target.path, p.cwd))
    return hit?.project ?? ''
  }, [target, projects.data])

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e))

  async function selectTarget(p: string) {
    setPath(p); setDigest(''); setError(''); setProposal(null); setPhase('select'); setCurrent(null)
    if (!p) return
    try { setCurrent(await api.readTarget(p)) } catch (e) { fail(e) }
  }

  async function previewDigest() {
    setError(''); setDigestBusy(true)
    try { setDigest(await api.buildDigest(project, days)) } catch (e) { fail(e) } finally { setDigestBusy(false) }
  }

  async function generate() {
    setError(''); setPhase('generating')
    try {
      const p = await api.generateProposal({targetPath: path, project, days, instruction})
      setProposal(p); setEdited(p.output); setEditing(false); setPhase('review')
    } catch (e) {
      fail(e); setPhase('select')
    }
  }

  async function apply() {
    if (!proposal) return
    setError(''); setApplyBusy(true)
    try {
      setApplied(await api.applyProposal(proposal.targetPath, edited, proposal.baseHash))
      if (auto.data && auto.data.jobId === proposal.jobId) await api.dismissAutoSuggestion()
      setPhase('applied')
    } catch (e) { fail(e) } finally { setApplyBusy(false) }
  }

  /** 自動生成された提案を確認画面に開く（適用は差分を見て人が押す）。 */
  function openAuto(p: Proposal) {
    setPath(p.targetPath); setProposal(p); setEdited(p.output); setEditing(false); setError(''); setPhase('review'); setAutoHidden(true)
  }

  async function dismissAuto() {
    setDismissBusy(true)
    try { await api.dismissAutoSuggestion(); setAutoHidden(true) } catch (e) { fail(e) } finally { setDismissBusy(false) }
  }

  function discard() {
    setProposal(null); setEditing(false); setPhase('select'); setError('')
  }

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('improve.title')}</h2>
      <p className="text-sm text-muted">{t('improve.intro')}</p>
      <ErrorBox message={error || targets.error} />

      {auto.data && !autoHidden && phase === 'select' && (
        <Card title={t('improve.autoTitle')}>
          <p className="text-sm">{t('improve.autoBody', {path: auto.data.targetPath})}</p>
          <div className="mt-3 flex gap-2">
            <button className="btn btn-primary" onClick={() => openAuto(auto.data as Proposal)}>{t('improve.reviewDiff')}</button>
            <LoadingButton className="btn btn-secondary" busy={dismissBusy} onClick={() => void dismissAuto()}>{t('common.discard')}</LoadingButton>
          </div>
        </Card>
      )}

      {(phase === 'select' || phase === 'generating') && (
        <Card title={t('improve.step1')}>
          <div className="grid gap-3 md:grid-cols-2">
            <label className="text-sm">{t('improve.targetFile')}
              <select className="mt-1 w-full" value={path} onChange={(e) => void selectTarget(e.target.value)} aria-label={t('improve.targetFile')} disabled={phase === 'generating'}>
                <option value="">{t('improve.choose')}</option>
                {targets.data?.map((tg) => <option key={tg.path} value={tg.path}>{t('improve.targetOption', {label: tg.label, path: tg.path})}{tg.exists ? '' : t('improve.notCreated')}</option>)}
              </select>
            </label>
            <label className="text-sm">{t('improve.targetPeriod')}
              <select className="mt-1 w-full" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t('improve.targetPeriod')} disabled={phase === 'generating'}>
                {[7, 30, 90].map((d) => <option key={d} value={d}>{t('common.lastDays', {n: d})}</option>)}
              </select>
            </label>
          </div>
          <label className="mt-3 block text-sm">{t('common.instruction')}
            <textarea className="mt-1 w-full" rows={3} value={instruction} onChange={(e) => setInstruction(e.target.value)} aria-label={t('common.instructionAria')} disabled={phase === 'generating'} />
          </label>
          {current && <p className="mt-2 text-xs text-muted">{t('improve.currentLines', {n: current.content.split('\n').length})}</p>}
          <div className="mt-3 flex gap-2">
            <LoadingButton className="btn btn-secondary" busy={digestBusy} busyLabel={t('improve.digestBusy')} disabled={!path || phase === 'generating'} onClick={() => void previewDigest()}>{t('improve.previewDigest')}</LoadingButton>
            <LoadingButton className="btn btn-primary" busy={phase === 'generating'} busyLabel={t('common.generating')} disabled={!path || digestBusy} onClick={() => void generate()}>{t('improve.generate')}</LoadingButton>
            {phase === 'generating' && <button className="btn btn-danger-outline" onClick={() => void api.cancelGeneration()}>{t('common.cancel')}</button>}
          </div>
          {phase === 'generating' && <Busy label={t('common.generatingClaude')} />}
        </Card>
      )}

      {digest && (phase === 'select' || phase === 'generating') && (
        <Card title={t('improve.digestTitle')}>
          <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs" data-testid="digest">{digest}</pre>
        </Card>
      )}

      {phase === 'review' && proposal && (
        <>
          <Card title={t('improve.rationale')}>
            {proposal.rationale ? <div className="prose prose-sm max-w-none text-sm"><Markdown>{proposal.rationale}</Markdown></div> : <p className="text-sm text-muted">{t('common.noRationale')}</p>}
          </Card>
          <Card title={t('improve.diffTitle')}>
            <DiffView original={proposal.original} proposed={edited} editing={editing} onChange={setEdited} />
            <div className="mt-3 flex gap-2">
              <button className="btn btn-secondary" onClick={() => setEditing((v) => !v)}>{editing ? t('common.finishEdit') : t('common.editRight')}</button>
              {edited !== proposal.output && <button className="btn btn-secondary" onClick={() => setEdited(proposal.output)}>{t('common.revertAi')}</button>}
              <span className="flex-1" />
              <button className="btn btn-secondary" disabled={applyBusy} onClick={discard}>{t('common.discard')}</button>
              <LoadingButton className="btn btn-primary" busy={applyBusy} busyLabel={t('common.applying')} disabled={edited === proposal.original} onClick={() => void apply()}>{t('common.apply')}</LoadingButton>
            </div>
          </Card>
        </>
      )}

      {phase === 'applied' && applied && (
        <Card title={t('common.applied')}>
          <p className="text-sm" role="status">{t('improve.appliedBody', {path: applied.path})}<code>{applied.id}</code>{t('common.backupSuffix')}</p>
          <button className="mt-3 btn btn-secondary" onClick={() => void selectTarget(path)}>{t('improve.continue')}</button>
        </Card>
      )}
      {targets.loading && !targets.data && <Loading />}
    </div>
  )
}
