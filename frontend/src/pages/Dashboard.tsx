import {useState} from 'react'
import {Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from 'recharts'
import {api} from '../api'
import {Card, ErrorBox, fmt, Kpi, Loading, shortProject} from '../components'
import {useAsync, useIndexVersion} from '../hooks'
import {useI18n} from '../i18n'

const periods = [7, 30, 90]

export default function Dashboard() {
  const [days, setDays] = useState(30)
  const ver = useIndexVersion()
  const {t} = useI18n()
  const {data, error, loading} = useAsync(() => api.overview(days), [days, ver])

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-bold">{t('dashboard.title')}</h2>
        <label className="text-sm">{t('dashboard.periodLabel')}
          <select className="ml-1" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t('common.period')}>
            {periods.map((p) => <option key={p} value={p}>{t('common.lastDays', {n: p})}</option>)}
          </select>
        </label>
      </div>
      <ErrorBox message={error} />
      {loading && !data && <Loading />}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-7">
            <Kpi label={t('dashboard.kpiSessions')} value={fmt(data.sessions)} />
            <Kpi label={t('dashboard.kpiMessages')} value={fmt(data.messages)} />
            <Kpi label={t('dashboard.kpiInputTokens')} value={fmt(data.inputTokens)} />
            <Kpi label={t('dashboard.kpiOutputTokens')} value={fmt(data.outputTokens)} />
            <Kpi label={t('dashboard.kpiCorrections')} value={fmt(data.corrections)} />
            <Kpi label={t('dashboard.kpiToolErrors')} value={fmt(data.toolErrors)} />
            <Kpi label={t('dashboard.kpiMemoryFiles')} value={fmt(data.memoryFiles)} />
          </div>
          <Card title={t('dashboard.daily')}>
            {data.daily?.length ? (
              <div style={{width: '100%', height: 240}}>
                <ResponsiveContainer>
                  <LineChart data={data.daily}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="date" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="sessions" name={t('dashboard.kpiSessions')} stroke="#3b82f6" />
                    <Line type="monotone" dataKey="messages" name={t('dashboard.kpiMessages')} stroke="#22c55e" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : <p className="text-sm text-muted">{t('dashboard.noPeriodData')}</p>}
          </Card>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title={t('dashboard.models')}>
              {data.models?.length ? (
                <div style={{width: '100%', height: 220}}>
                  <ResponsiveContainer>
                    <BarChart data={data.models}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="model" tick={{fontSize: 11}} />
                      <YAxis allowDecimals={false} />
                      <Tooltip />
                      <Bar dataKey="messages" name={t('dashboard.responses')} fill="#8b5cf6" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <p className="text-sm text-muted">{t('common.noData')}</p>}
              <table className="mt-2 w-full text-xs">
                <tbody>
                  {data.models?.map((m) => (
                    <tr key={m.model}><td>{m.model}</td><td className="text-right">{t('dashboard.responsesCount', {n: fmt(m.messages)})}</td>
                      <td className="text-right">{fmt(m.inputTokens + m.outputTokens)} tok</td></tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Card title={t('dashboard.projects')}>
              {data.projects?.length ? (
                <ul className="space-y-1 text-sm">
                  {data.projects.map((p) => (
                    <li key={p.project} className="flex justify-between">
                      <span title={p.cwd}>{shortProject(p.project)}</span><span>{t('dashboard.sessionsCount', {n: fmt(p.sessions)})}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-muted">{t('common.noData')}</p>}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
