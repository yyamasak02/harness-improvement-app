import {useState} from 'react'
import {api} from '../api'
import {Card, ErrorBox, Loading, LoadingButton} from '../components'
import DiffView from '../DiffView'
import {useAsync, useIndexVersion} from '../hooks'
import {useI18n} from '../i18n'
import type {TargetContent} from '../types'

const base = (p: string) => p.split(/[\\/]/).pop() ?? p

function Editor({path, onApplied}: {path: string; onApplied: (id: string) => void}) {
  const [ver, setVer] = useState(0)
  const cur = useAsync(() => api.readTarget(path), [path, ver])
  return cur.data ? <Inner key={cur.data.hash} cur={cur.data} onApplied={(id) => { onApplied(id); setVer((v) => v + 1) }} />
    : cur.error ? <ErrorBox message={cur.error} /> : <Loading />
}

function Inner({cur, onApplied}: {cur: TargetContent; onApplied: (id: string) => void}) {
  const [text, setText] = useState(cur.content)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState('')
  const [applying, setApplying] = useState(false)
  const changed = text !== cur.content
  const {t} = useI18n()

  async function apply() {
    setError(''); setApplying(true)
    try {
      const m = await api.applyProposal(cur.target.path, text, cur.hash)
      onApplied(m.id)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); setApplying(false) }
  }

  return (
    <div className="space-y-3">
      <ErrorBox message={error} />
      <div className="break-all text-sm text-muted">{cur.target.path}</div>
      {editing ? (
        <>
          <DiffView original={cur.content} proposed={text} editing onChange={setText} />
          <div className="flex gap-2">
            <LoadingButton className="btn btn-primary" busy={applying} busyLabel={t('common.applying')} disabled={!changed} onClick={() => void apply()}>{t('common.apply')}</LoadingButton>
            <button className="btn btn-secondary" disabled={applying} onClick={() => { setText(cur.content); setEditing(false) }}>{t('common.discard')}</button>
          </div>
          <p className="text-xs text-muted">{t('memory.applyNote')}</p>
        </>
      ) : (
        <>
          <pre data-testid="memory-body" className="max-h-96 overflow-auto whitespace-pre-wrap rounded-ctl border bg-subtle p-3 text-sm">{cur.content}</pre>
          <button className="btn btn-secondary" onClick={() => setEditing(true)}>{t('memory.edit')}</button>
        </>
      )}
    </div>
  )
}

export default function Memory() {
  const idxVer = useIndexVersion()
  const {t} = useI18n()
  const [ver, setVer] = useState(0)
  const list = useAsync(() => api.listMemories(), [idxVer, ver])
  const [selected, setSelected] = useState('')
  const [notice, setNotice] = useState('')

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('memory.title')}</h2>
      <p className="text-sm text-muted">{t('memory.intro')}</p>
      <ErrorBox message={list.error} />
      {notice && <p role="status" className="alert alert-success">{notice}</p>}
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card title={t('memory.list')}>
          <ul className="space-y-2" aria-label={t('memory.list')}>
            {list.data?.map((m) => (
              <li key={m.target.path}>
                <button className="list-item" aria-current={selected === m.target.path ? true : undefined}
                  onClick={() => { setSelected(m.target.path); setNotice('') }}>
                  <div className="text-xs text-muted">{m.project}</div>
                  <div className="break-all">{base(m.target.path)}</div>
                  <div className="mt-1 flex gap-1 text-xs">
                    {m.stale && <span className="badge badge-warning">{t('memory.stale')}</span>}
                    {m.duplicateOf.length > 0 && (
                      <span className="badge badge-warning" title={m.duplicateOf.join('\n')}>{t('memory.duplicate', {list: m.duplicateOf.map(base).join(', ')})}</span>
                    )}
                  </div>
                </button>
              </li>
            ))}
            {list.data?.length === 0 && <li className="text-sm text-muted">{t('common.noMemories')}</li>}
          </ul>
        </Card>
        <Card title={t('common.content')}>
          {selected ? <Editor key={selected} path={selected} onApplied={(id) => { setNotice(t('memory.appliedNotice', {id})); setVer((v) => v + 1) }} />
            : <p className="text-sm text-muted">{t('memory.select')}</p>}
        </Card>
      </div>
    </div>
  )
}
