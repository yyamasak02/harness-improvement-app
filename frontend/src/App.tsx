import {useCallback, useEffect, useState} from 'react'
import {HashRouter, NavLink, Route, Routes} from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import Sessions from './pages/Sessions'
import Improve from './pages/Improve'
import Memory from './pages/Memory'
import Skills from './pages/Skills'
import Reports from './pages/Reports'
import Extensions from './pages/Extensions'
import History from './pages/History'
import Settings from './pages/Settings'
import {api} from './api'
import {Icon} from './components'
import type {IconName} from './components'
import {I18nProvider, useI18n} from './i18n'
import {resolveLang} from './messages'
import type {MessageKey} from './messages'

const nav: {to: string; label: MessageKey; icon: IconName}[] = [
  {to: '/', label: 'nav.dashboard', icon: 'home'},
  {to: '/sessions', label: 'nav.sessions', icon: 'sessions'},
  {to: '/improve', label: 'nav.improve', icon: 'improve'},
  {to: '/memory', label: 'nav.memory', icon: 'memory'},
  {to: '/skills', label: 'nav.skills', icon: 'skills'},
  {to: '/reports', label: 'nav.reports', icon: 'reports'},
  {to: '/extensions', label: 'nav.extensions', icon: 'extensions'},
  {to: '/history', label: 'nav.history', icon: 'history'},
  {to: '/settings', label: 'nav.settings', icon: 'settings'},
]

const systemLanguage = () => (typeof navigator !== 'undefined' ? navigator.language : '')

export default function App() {
  const [preference, setPreference] = useState('')
  useEffect(() => {
    let alive = true
    api.settings().then((c) => alive && setPreference(c.language ?? ''), () => undefined)
    return () => { alive = false }
  }, [])
  const setLanguage = useCallback((p: string) => setPreference(p), [])
  const lang = resolveLang(preference, systemLanguage())
  useEffect(() => { document.documentElement.lang = lang }, [lang])
  return (
    <I18nProvider lang={lang} setLanguage={setLanguage}>
      <Shell />
    </I18nProvider>
  )
}

function Shell() {
  const {t} = useI18n()
  return (
    <HashRouter>
      <div className="flex h-screen overflow-hidden bg-canvas text-fg">
        <aside className="w-40 shrink-0 overflow-y-auto border-r bg-surface p-3 md:w-56 md:p-4">
          <h1 className="mb-0.5 text-lg font-bold tracking-tight">harness-app</h1>
          <p className="mb-5 text-xs text-muted">{t('app.subtitle')}</p>
          <nav className="flex flex-col gap-1" aria-label={t('app.navLabel')}>
            {nav.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.to === '/'}
                className={({isActive}) => `flex items-center gap-2.5 rounded-ctl px-3 py-2 text-sm font-medium transition-colors ${isActive ? 'bg-accent text-white shadow-sm' : 'text-muted hover:bg-subtle hover:text-fg'}`}>
                <Icon name={n.icon} />
                <span className="min-w-0 break-words">{t(n.label)}</span>
              </NavLink>
            ))}
          </nav>
        </aside>
        <main className="min-w-0 flex-1 overflow-auto p-4 md:p-6">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/sessions" element={<Sessions />} />
            <Route path="/improve" element={<Improve />} />
            <Route path="/memory" element={<Memory />} />
            <Route path="/skills" element={<Skills />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/extensions" element={<Extensions />} />
            <Route path="/history" element={<History />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </main>
      </div>
    </HashRouter>
  )
}
