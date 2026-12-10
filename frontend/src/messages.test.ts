import {describe, expect, it} from 'vitest'
import {dictionaries, format, languages, resolveLang, translate} from './messages'
import type {MessageKey} from './messages'

const japanese = /[぀-ヿ㐀-鿿！-｠]/
const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()

const uiSources = import.meta.glob<string>(['./App.tsx', './components.tsx', './DiffView.tsx', './pages/*.tsx', '!./**/*.test.tsx'], {
  query: '?raw',
  import: 'default',
  eager: true,
})

export const stripComments = (code: string): string =>
  code.replace(/\/\*[\s\S]*?\*\//g, '').split('\n').filter((l) => !l.trim().startsWith('//')).join('\n')

export const hardcodedJapanese = (code: string): string[] =>
  stripComments(code).split('\n').map((l) => l.trim()).filter((l) => japanese.test(l))

describe('辞書', () => {
  const jaKeys = Object.keys(dictionaries.ja).sort()

  it.each(languages)('%s は日本語と同じキーを持ち、空の訳がない（未翻訳キーの検出）', (lang) => {
    expect(Object.keys(dictionaries[lang]).sort()).toEqual(jaKeys)
    const empty = jaKeys.filter((k) => !dictionaries[lang][k as MessageKey]?.trim())
    expect(empty).toEqual([])
  })

  it.each(languages)('%s のプレースホルダーは日本語と一致する', (lang) => {
    const mismatched = jaKeys.filter((k) => placeholders(dictionaries[lang][k as MessageKey]).join() !== placeholders(dictionaries.ja[k as MessageKey]).join())
    expect(mismatched).toEqual([])
  })

  it('英語の訳に日本語が残っていない（訳し忘れの検出）', () => {
    const untranslated = jaKeys.filter((k) => japanese.test(dictionaries.en[k as MessageKey]))
    expect(untranslated).toEqual([])
  })
})

describe('画面のソース', () => {
  it('画面のソースを実際に読めている（検査が空振りしない）', () => {
    expect(Object.keys(uiSources).length).toBeGreaterThanOrEqual(12)
  })

  it('画面に日本語の文言を直書きしていない（辞書を通す）', () => {
    const found = Object.entries(uiSources).flatMap(([path, code]) => hardcodedJapanese(code).map((l) => `${path}: ${l}`))
    expect(found).toEqual([])
  })

  it('直書きの検出はコメントを除外し、文言を見つける', () => {
    const code = "/** 説明 */\n// 説明\nconst a = <p>{t('x')}</p>\nconst b = <p>未翻訳</p>\n"
    expect(hardcodedJapanese(code)).toEqual(['const b = <p>未翻訳</p>'])
  })
})

describe('翻訳の補助', () => {
  it.each([
    ['ja', 'en-US', 'ja'],
    ['en', 'ja-JP', 'en'],
    ['', 'ja-JP', 'ja'],
    ['', 'ja', 'ja'],
    ['', 'en-US', 'en'],
    ['', 'fr-FR', 'en'],
    ['', '', 'en'],
    ['xx', 'ja-JP', 'ja'],
  ])('resolveLang(%j, %j) = %s', (pref, sys, want) => {
    expect(resolveLang(pref, sys)).toBe(want)
  })

  it('プレースホルダーを埋め、無い値はそのまま残す', () => {
    expect(format('{a} と {b}', {a: 1})).toBe('1 と {b}')
    expect(format('なし')).toBe('なし')
  })

  it('言語ごとに訳を返す', () => {
    expect(translate('ja', 'common.lastDays', {n: 7})).toBe('直近 7 日')
    expect(translate('en', 'common.lastDays', {n: 7})).toBe('Last 7 days')
  })
})
