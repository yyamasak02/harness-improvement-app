import {useEffect, useState} from 'react'
import {api} from '../api'
import {Busy, Card, ErrorBox, Loading, LoadingButton} from '../components'
import {useAsync} from '../hooks'
import {useI18n} from '../i18n'
import {languageNames, languages} from '../messages'
import type {MessageKey, Params} from '../messages'
import type {Config, MaskPattern} from '../types'

const lines = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean)

/** 不正な正規表現のメッセージを返す（問題なければ空文字）。 */
export function regexError(p: MaskPattern, fallback = 'invalid'): string {
  try { new RegExp(p.regex); return '' } catch (e) { return e instanceof Error ? e.message : fallback }
}

export default function Settings() {
  const {t, locale, setLanguage} = useI18n()
  const loaded = useAsync(() => api.settings(), [])
  const claude = useAsync(() => api.checkClaude(), [loaded.data?.claudePath])
  const suggest = useAsync(() => api.autoSuggestStatus(), [])
  const status = useAsync(() => api.settingsStatus(), [])
  const version = useAsync(() => api.version(), [])
  const [cfg, setCfg] = useState<Config | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{key: MessageKey; params?: Params} | null>(null)
  const [saving, setSaving] = useState(false)
  const [rebuilding, setRebuilding] = useState(false)

  useEffect(() => { if (loaded.data) setCfg(loaded.data) }, [loaded.data])

  if (loaded.error) return <ErrorBox message={loaded.error} />
  if (!cfg) return <Loading />

  const set = <K extends keyof Config>(k: K, v: Config[K]) => setCfg({...cfg, [k]: v})
  const badRegex = cfg.maskPatterns.some((p) => regexError(p, t('settings.invalidRegex')))

  async function save() {
    setError(''); setNotice(null); setSaving(true)
    try { await api.saveSettings(cfg as Config); setLanguage((cfg as Config).language); setNotice({key: 'settings.saved'}); } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setSaving(false) }
  }
  async function rebuild() {
    setError(''); setNotice(null); setRebuilding(true)
    try {
      const s = await api.reindex(true)
      setNotice({key: 'settings.reindexed', params: {ingested: s.Ingested, broken: s.BrokenLines}})
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setRebuilding(false) }
  }

  return (
    <div className="max-w-3xl space-y-4">
      <h2 className="text-xl font-bold">{t('settings.title')}</h2>
      {status.data?.newerFormat && <p role="alert" className="alert alert-warning">{status.data.message}</p>}
      <ErrorBox message={error} />
      {notice && <p role="status" className="alert alert-success">{t(notice.key, notice.params)}</p>}

      <Card title={t('settings.claudeCard')}>
        {claude.data && !claude.data.found && (
          <div role="alert" className="mb-3 alert alert-warning">
            {t('settings.notFound')}
            {t('settings.notFoundExample')}<code>~/.local/bin/claude</code>{t('settings.notFoundOr')}<code>/opt/homebrew/bin/claude</code>{t('settings.notFoundRun')}<code>which claude</code>{t('settings.notFoundRunEnd')}
          </div>
        )}
        {claude.data?.found && <p className="mb-2 text-xs text-success-fg">{t('settings.detected', {path: claude.data.path})}</p>}
        <label className="block text-sm">{t('settings.pathLabel')}
          <input className="mt-1 w-full" aria-label={t('settings.pathAria')} value={cfg.claudePath} onChange={(e) => set('claudePath', e.target.value)} />
        </label>
        <label className="mt-3 block text-sm">{t('settings.modelLabel')}
          <input className="mt-1 w-full" aria-label={t('settings.modelAria')} value={cfg.model} onChange={(e) => set('model', e.target.value)} />
        </label>
        <label className="mt-3 block text-sm">{t('settings.timeoutLabel')}
          <input type="number" min={10} className="mt-1 w-32" aria-label={t('settings.timeoutAria')} value={cfg.timeoutSeconds} onChange={(e) => set('timeoutSeconds', Number(e.target.value))} />
        </label>
      </Card>

      <Card title={t('settings.languageCard')}>
        <select aria-label={t('settings.languageAria')} value={cfg.language} onChange={(e) => set('language', e.target.value)}>
          <option value="">{t('settings.languageAuto')}</option>
          {languages.map((l) => <option key={l} value={l}>{languageNames[l]}</option>)}
        </select>
        <p className="mt-1 text-xs text-muted">{t('settings.languageNote')}</p>
      </Card>

      <Card title={t('settings.dailyCard')}>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" aria-label={t('settings.dailyAria')} checked={cfg.dailyReportEnabled} onChange={(e) => set('dailyReportEnabled', e.target.checked)} />
          {t('settings.dailyText')}
        </label>
        <label className="mt-3 block text-sm">{t('settings.dailyTimeLabel')}
          <input className="mt-1 w-32" aria-label={t('settings.dailyTimeAria')} placeholder="21:00" value={cfg.dailyReportTime} onChange={(e) => set('dailyReportTime', e.target.value)} />
        </label>
      </Card>

      <Card title={t('settings.autoCard')}>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" aria-label={t('settings.autoAria')} checked={cfg.autoSuggestEnabled} onChange={(e) => set('autoSuggestEnabled', e.target.checked)} />
          {t('settings.autoText')}
        </label>
        <p className="mt-1 text-xs text-muted">
          {t('settings.autoNote1')}
          {t('settings.autoNote2')}
        </p>
        {suggest.data?.running && <Busy label={t('settings.autoRunning')} />}
        {suggest.data?.lastAttemptAt && <p className="mt-1 text-xs text-muted">{t('settings.lastAttempt', {at: new Date(suggest.data.lastAttemptAt).toLocaleString(locale)})}</p>}
        {suggest.data?.hasProposal && <p className="mt-1 text-xs text-success-fg">{t('settings.hasProposal')}</p>}
        <ErrorBox message={suggest.data?.lastError ? t('settings.autoFailed', {err: suggest.data.lastError}) : ''} />
      </Card>

      <Card title={t('settings.ingestCard')}>
        <label className="block text-sm">{t('settings.excludedLabel')}
          <textarea className="mt-1 w-full font-mono text-xs" rows={3} aria-label={t('settings.excludedAria')} value={cfg.excludedProjects.join('\n')} onChange={(e) => set('excludedProjects', lines(e.target.value))} />
        </label>
        <label className="mt-3 block text-sm">{t('settings.correctionLabel')}
          <textarea className="mt-1 w-full font-mono text-xs" rows={5} aria-label={t('settings.correctionAria')} value={cfg.correctionPatterns.join('\n')} onChange={(e) => set('correctionPatterns', lines(e.target.value))} />
        </label>
        <p className="mt-1 text-xs text-muted">{t('settings.ingestNote')}</p>
      </Card>

      <Card title={t('settings.maskCard')}>
        <ul className="space-y-2">
          {cfg.maskPatterns.map((p, i) => {
            const err = regexError(p, t('settings.invalidRegex'))
            return (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <input className="w-32" aria-label={t('settings.patternNameAria', {n: i + 1})} placeholder={t('settings.patternNamePlaceholder')} value={p.name}
                  onChange={(e) => set('maskPatterns', cfg.maskPatterns.map((x, j) => (j === i ? {...x, name: e.target.value} : x)))} />
                <input className="flex-1 font-mono text-sm" aria-label={t('settings.regexAria', {n: i + 1})} placeholder={t('settings.regexPlaceholder')} value={p.regex}
                  onChange={(e) => set('maskPatterns', cfg.maskPatterns.map((x, j) => (j === i ? {...x, regex: e.target.value} : x)))} />
                <button className="btn btn-secondary" onClick={() => set('maskPatterns', cfg.maskPatterns.filter((_, j) => j !== i))}>{t('settings.delete')}</button>
                {err && <span className="w-full text-xs text-danger-fg">{t('settings.regexInvalid', {err})}</span>}
              </li>
            )
          })}
        </ul>
        <button className="mt-2 btn btn-secondary" onClick={() => set('maskPatterns', [...cfg.maskPatterns, {name: '', regex: ''}])}>{t('settings.addPattern')}</button>
      </Card>

      <Card title={t('settings.versionCard')}>
        <p className="text-sm">{t('settings.currentVersion')}<span data-testid="app-version">{version.data ?? t('settings.fetching')}</span></p>
        <p className="mt-1 text-xs text-muted">{t('settings.versionNote')}</p>
      </Card>

      <div className="flex flex-wrap gap-2">
        <LoadingButton className="btn btn-primary" busy={saving} busyLabel={t('settings.saving')} disabled={badRegex || rebuilding} onClick={() => void save()}>{t('settings.save')}</LoadingButton>
        <LoadingButton className="btn btn-secondary" busy={rebuilding} busyLabel={t('settings.rebuilding')} disabled={saving} onClick={() => void rebuild()}>{t('settings.rebuild')}</LoadingButton>
        <button className="btn btn-secondary" onClick={() => void api.openDataDir()}>{t('settings.openDataDir')}</button>
      </div>
    </div>
  )
}
