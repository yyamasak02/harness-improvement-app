import {FormEvent, useState} from 'react'
import {api} from '../api'
import {Card, ErrorBox, fmt, Loading, shortProject} from '../components'
import {useAsync, useIndexVersion} from '../hooks'
import {useI18n} from '../i18n'
import type {Message} from '../types'

const periods = [0, 7, 30, 90]

export function MessageRow({m}: {m: Message}) {
  const {t} = useI18n()
  const tone = m.isError ? 'border-danger-line bg-danger-soft' : m.isCorrection ? 'border-warning-line bg-warning-soft'
    : m.role === 'user' ? 'border-accent/40 bg-accent-soft' : 'border-line bg-surface'
  const kind = m.kind === 'text' ? t(m.role === 'user' ? 'sessions.user' : 'sessions.assistant') : m.kind === 'tool_use' ? t('sessions.toolUse', {tool: m.tool}) : t('sessions.toolResult', {tool: m.tool || '?'})
  return (
    <li className={`rounded border-l-4 p-2 text-sm ${tone}`} data-testid="message">
      <div className="mb-1 flex gap-2 text-xs text-muted">
        <span>{m.ts.replace('T', ' ').replace('Z', '')}</span><span>{kind}</span>
        {m.isCorrection && <span className="font-semibold text-warning-fg">{t('common.correction')}</span>}
        {m.isError && <span className="font-semibold text-danger-fg">{t('common.error')}</span>}
      </div>
      <pre className="whitespace-pre-wrap break-words font-sans">{m.text}</pre>
    </li>
  )
}

function Detail({id}: {id: string}) {
  const {data, error, loading} = useAsync(() => api.getSession(id), [id])
  const {t} = useI18n()
  if (loading && !data) return <Loading />
  if (error) return <ErrorBox message={error} />
  if (!data) return null
  const s = data.session
  return (
    <div className="space-y-3">
      <div className="text-sm text-muted">
        <div>{t('sessions.idBranch', {id: s.id, branch: s.gitBranch || t('sessions.unknownBranch')})}</div>
        <div>{s.cwd}</div>
        <div>{t('sessions.detailStats', {corrections: s.corrections, errors: s.toolErrors, tokens: fmt(s.inputTokens + s.outputTokens)})}</div>
      </div>
      <ul className="space-y-2">{data.messages.map((m) => <MessageRow key={m.id} m={m} />)}</ul>
    </div>
  )
}

export default function Sessions() {
  const [project, setProject] = useState('')
  const [days, setDays] = useState(0)
  const [query, setQuery] = useState('')
  const [submitted, setSubmitted] = useState('')
  const [selected, setSelected] = useState('')
  const ver = useIndexVersion()
  const {t} = useI18n()
  const projects = useAsync(() => api.listProjects(), [ver])
  const list = useAsync(() => api.listSessions(project, days, 200), [project, days, ver])
  const hits = useAsync(() => (submitted ? api.search(submitted) : Promise.resolve([])), [submitted, ver])

  const onSearch = (e: FormEvent) => { e.preventDefault(); setSubmitted(query.trim()) }

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('sessions.title')}</h2>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">{t('sessions.project')}
          <select className="ml-1" value={project} onChange={(e) => setProject(e.target.value)} aria-label={t('sessions.project')}>
            <option value="">{t('sessions.all')}</option>
            {projects.data?.map((p) => <option key={p.project} value={p.project}>{shortProject(p.project)}</option>)}
          </select>
        </label>
        <label className="text-sm">{t('common.period')}
          <select className="ml-1" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t('common.period')}>
            {periods.map((p) => <option key={p} value={p}>{p === 0 ? t('sessions.periodAll') : t('common.lastDays', {n: p})}</option>)}
          </select>
        </label>
        <form onSubmit={onSearch} className="flex gap-2">
          <input placeholder={t('sessions.search')} aria-label={t('sessions.search')} value={query} onChange={(e) => setQuery(e.target.value)} />
          <button className="btn btn-primary" type="submit">{t('sessions.searchButton')}</button>
          {submitted && <button type="button" className="btn btn-secondary" onClick={() => { setQuery(''); setSubmitted('') }}>{t('sessions.clear')}</button>}
        </form>
      </div>
      <ErrorBox message={list.error || hits.error} />
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card title={submitted ? t('sessions.searchResultsTitle', {q: submitted}) : t('sessions.list')}>
          {submitted ? (
            <ul className="space-y-2" aria-label={t('sessions.searchResults')}>
              {hits.data?.map((h) => (
                <li key={h.messageId}>
                  <button className="list-item" onClick={() => setSelected(h.sessionId)}>
                    <div className="text-xs text-muted">{h.ts.slice(0, 10)} {h.role} {h.sessionId}</div>
                    <div className="line-clamp-2">{h.text}</div>
                  </button>
                </li>
              ))}
              {hits.data?.length === 0 && <li className="text-sm text-muted">{t('sessions.noHits')}</li>}
            </ul>
          ) : (
            <ul className="space-y-2" aria-label={t('sessions.list')}>
              {list.data?.map((s) => (
                <li key={s.id}>
                  <button className="list-item" aria-current={selected === s.id ? true : undefined} onClick={() => setSelected(s.id)}>
                    <div className="font-medium">{s.startedAt.slice(0, 16).replace('T', ' ')}</div>
                    <div className="text-xs text-muted">{shortProject(s.project)} / {s.gitBranch}</div>
                    <div className="text-xs">
                      {t('sessions.utterances', {n: s.userMsgs + s.assistantMsgs})}
                      {s.corrections > 0 && <span className="ml-2 text-warning-fg">{t('sessions.correctionsCount', {n: s.corrections})}</span>}
                      {s.toolErrors > 0 && <span className="ml-2 text-danger-fg">{t('sessions.errorsCount', {n: s.toolErrors})}</span>}
                    </div>
                  </button>
                </li>
              ))}
              {list.data?.length === 0 && <li className="text-sm text-muted">{t('sessions.empty')}</li>}
            </ul>
          )}
        </Card>
        <Card title={t('sessions.detail')}>
          {selected ? <Detail id={selected} /> : <p className="text-sm text-muted">{t('sessions.selectHint')}</p>}
        </Card>
      </div>
    </div>
  )
}
