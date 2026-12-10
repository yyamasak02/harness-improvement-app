import {useEffect, useState} from 'react'
import Markdown from 'react-markdown'
import {api} from '../api'
import {Card, ErrorBox, LoadingButton} from '../components'
import {useAsync} from '../hooks'
import {useI18n} from '../i18n'

export default function Reports() {
  const {t} = useI18n()
  const [ver, setVer] = useState(0)
  const list = useAsync(() => api.listReports(), [ver])
  const [selected, setSelected] = useState('')
  const [body, setBody] = useState('')
  const [plist, setPlist] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e))

  useEffect(() => {
    if (!selected) { setBody(''); return }
    let alive = true
    api.readReport(selected).then((b) => alive && setBody(b), (e) => alive && fail(e))
    return () => { alive = false }
  }, [selected])

  useEffect(() => {
    const offDone = api.onEvent('report:done', () => setVer((v) => v + 1))
    const offErr = api.onEvent('report:error', (m) => setError(t('reports.autoError', {msg: String(m)})))
    return () => { offDone(); offErr() }
  }, [t])

  async function generate() {
    setError(''); setNotice(''); setBusy(true)
    try {
      const r = await api.generateReport('')
      setNotice(t('reports.saved', {date: r.date})); setVer((v) => v + 1); setSelected(r.date)
      setBody(await api.readReport(r.date))
    } catch (e) { fail(e) } finally { setBusy(false) }
  }

  async function showPlist() {
    setError('')
    try { setPlist(await api.launchdPlist()) } catch (e) { fail(e) }
  }

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('reports.title')}</h2>
      <p className="text-sm text-muted">
        {t('reports.intro1')}
        {t('reports.intro2')}
      </p>
      <ErrorBox message={error || list.error} />
      {notice && <p role="status" className="alert alert-success">{notice}</p>}
      <div className="flex gap-2">
        <LoadingButton className="btn btn-primary" busy={busy} busyLabel={t('common.generating')} onClick={generate}>{t('reports.generate')}</LoadingButton>
        <button className="btn btn-secondary" onClick={showPlist}>{t('reports.plistButton')}</button>
      </div>
      {plist && (
        <Card title={t('reports.plistTitle')}>
          <p className="mb-2 text-xs text-muted">
            {t('reports.plistNote')}
          </p>
          <textarea readOnly aria-label="plist" className="w-full font-mono text-xs" rows={14} value={plist} />
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
        <Card title={t('reports.list')}>
          <ul className="space-y-1" aria-label={t('reports.list')}>
            {list.data?.map((r) => (
              <li key={r.date}>
                <button className="list-item" aria-current={selected === r.date ? true : undefined}
                  onClick={() => setSelected(r.date)}>{r.date}</button>
              </li>
            ))}
            {list.data?.length === 0 && <li className="text-sm text-muted">{t('reports.empty')}</li>}
          </ul>
        </Card>
        <Card title={t('common.content')}>
          {selected ? <div className="prose max-w-none text-sm"><Markdown>{body}</Markdown></div>
            : <p className="text-sm text-muted">{t('reports.select')}</p>}
        </Card>
      </div>
    </div>
  )
}
