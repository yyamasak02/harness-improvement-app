import {useState} from 'react'
import {api} from '../api'
import {Busy, Card, ErrorBox, Loading} from '../components'
import DiffView from '../DiffView'
import {useAsync} from '../hooks'
import {useI18n} from '../i18n'
import type {MessageKey} from '../messages'

const opLabel: Record<string, MessageKey> = {apply: 'history.opApply', rollback: 'history.opRollback'}

function Detail({id, onRollback, rolling}: {id: string; onRollback: () => void; rolling: boolean}) {
  const {data, error, loading} = useAsync(() => api.getBackup(id), [id])
  const {t} = useI18n()
  if (loading && !data) return <Loading />
  if (error) return <ErrorBox message={error} />
  if (!data) return null
  return (
    <div className="space-y-3">
      <div className="text-sm text-muted">
        <div>{data.path}</div>
        <div>{opLabel[data.op] ? t(opLabel[data.op]) : data.op} ({data.time.replace('T', ' ').replace('Z', '')}){!data.existed && t('history.newFile')}</div>
      </div>
      <DiffView original={data.before} proposed={data.after} editing={false} onChange={() => undefined} />
      {data.op === 'apply' && (
        <button className="btn btn-danger-outline" disabled={rolling} onClick={onRollback}>{t('history.rollbackThis')}</button>
      )}
    </div>
  )
}

export default function History() {
  const [ver, setVer] = useState(0)
  const {t} = useI18n()
  const list = useAsync(() => api.listBackups(), [ver])
  const [selected, setSelected] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [rolling, setRolling] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function rollback() {
    setConfirming(false); setError(''); setRolling(true)
    try {
      const m = await api.rollback(selected)
      setNotice(t('history.rolledBack', {id: m.id}))
      setSelected(m.id); setVer((v) => v + 1)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setRolling(false) }
  }

  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t('history.title')}</h2>
      <p className="text-sm text-muted">{t('history.intro')}</p>
      <ErrorBox message={error || list.error} />
      {rolling && <Busy label={t('history.rolling')} />}
      {notice && <p role="status" className="alert alert-success">{notice}</p>}
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card title={t('history.list')}>
          <ul className="space-y-2" aria-label={t('history.listAria')}>
            {list.data?.map((h) => (
              <li key={h.id}>
                <button className="list-item" aria-current={selected === h.id ? true : undefined} onClick={() => { setSelected(h.id); setNotice('') }}>
                  <div className="text-xs text-muted">{h.time.replace('T', ' ').replace('Z', '')} / {opLabel[h.op] ? t(opLabel[h.op]) : h.op}</div>
                  <div className="break-all">{h.path}</div>
                </button>
              </li>
            ))}
            {list.data?.length === 0 && <li className="text-sm text-muted">{t('history.empty')}</li>}
          </ul>
        </Card>
        <Card title={t('history.diff')}>
          {selected ? <Detail key={selected} id={selected} onRollback={() => setConfirming(true)} rolling={rolling} /> : <p className="text-sm text-muted">{t('history.select')}</p>}
        </Card>
      </div>
      {confirming && (
        <div className="fixed inset-0 flex items-center justify-center bg-black/40" role="presentation">
          <div role="dialog" aria-modal="true" aria-label={t('history.confirmAria')} className="w-96 max-w-[calc(100vw-2rem)] rounded-card border bg-surface p-5 shadow-pop">
            <p className="mb-4 text-sm">{t('history.confirmBody')}</p>
            <div className="flex justify-end gap-2">
              <button className="btn btn-secondary" onClick={() => setConfirming(false)}>{t('common.cancel')}</button>
              <button className="btn btn-danger" onClick={() => void rollback()}>{t('history.confirmDo')}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
