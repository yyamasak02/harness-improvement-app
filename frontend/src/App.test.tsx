import {render, screen, within} from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import {api} from './api'
import {dictionaries} from './messages'
import type {Lang, MessageKey} from './messages'

const navKeys: MessageKey[] = ['nav.dashboard', 'nav.sessions', 'nav.improve', 'nav.memory', 'nav.skills', 'nav.reports', 'nav.extensions', 'nav.history', 'nav.settings']
const headingKeys: MessageKey[] = ['dashboard.title', 'sessions.title', 'improve.title', 'memory.title', 'skills.title', 'reports.title', 'extensions.title', 'history.title', 'settings.title']

const useSystemLanguage = (lang: string) => vi.spyOn(navigator, 'language', 'get').mockReturnValue(lang)

beforeEach(() => { useSystemLanguage('ja-JP') })
afterEach(() => { vi.restoreAllMocks() })

test('サイドバーから画面を移動できる', async () => {
  window.location.hash = '#/'
  render(<App />)
  expect(screen.getByRole('heading', {name: '概要'})).toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', {name: '変更履歴'}))
  expect(screen.getByRole('heading', {name: '変更履歴'})).toBeInTheDocument()
})

test('小さいウィンドウでもはみ出さないよう、サイドバーはスクロール・本文は縮められる（実レイアウトは E2E で検証）', () => {
  window.location.hash = '#/'
  const {container} = render(<App />)
  expect(container.querySelector('aside')).toHaveClass('overflow-y-auto')
  expect(container.querySelector('main')).toHaveClass('min-w-0')
})

test.each<[Lang, string]>([['ja', 'en-US'], ['en', 'ja-JP']])('設定の言語 %s で全画面の見出しとナビが切り替わる', async (lang, system) => {
  useSystemLanguage(system)
  const base = await api.settings()
  vi.spyOn(api, 'settings').mockResolvedValue({...base, language: lang})
  window.location.hash = '#/'
  render(<App />)
  const dict = dictionaries[lang]
  const nav = screen.getByRole('navigation')
  expect(await within(nav).findByRole('link', {name: dict['nav.dashboard']})).toBeInTheDocument()
  for (let i = 0; i < navKeys.length; i++) {
    await userEvent.click(within(nav).getByRole('link', {name: dict[navKeys[i]]}))
    expect(await screen.findByRole('heading', {level: 2, name: dict[headingKeys[i]]})).toBeInTheDocument()
  }
  expect(document.documentElement.lang).toBe(lang)
})

test('言語が自動のときは OS の言語に従う（日本語以外は英語）', async () => {
  useSystemLanguage('fr-FR')
  window.location.hash = '#/'
  render(<App />)
  expect(screen.getByRole('heading', {name: 'Overview'})).toBeInTheDocument()
  expect(screen.getByRole('link', {name: 'Settings'})).toBeInTheDocument()
})

test('設定画面で言語を保存すると画面の文言が切り替わる', async () => {
  window.location.hash = '#/settings'
  render(<App />)
  await userEvent.selectOptions(await screen.findByLabelText('表示言語'), 'en')
  await userEvent.click(screen.getByRole('button', {name: '保存'}))
  expect(await screen.findByRole('heading', {name: 'Settings'})).toBeInTheDocument()
  expect(screen.getByText('Saved')).toBeInTheDocument()
  expect(screen.getByRole('link', {name: 'History'})).toBeInTheDocument()
  expect((await api.settings()).language).toBe('en')
})
