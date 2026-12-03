import {createContext, useCallback, useContext, useMemo} from 'react'
import type {ReactNode} from 'react'
import {locales, translate} from './messages'
import type {Lang, MessageKey, Params} from './messages'

export interface I18n {
  lang: Lang
  locale: string
  t: (key: MessageKey, params?: Params) => string
  setLanguage: (preference: string) => void
}

interface Value { lang: Lang; setLanguage: (preference: string) => void }

const I18nContext = createContext<Value>({lang: 'ja', setLanguage: () => undefined})

export function I18nProvider({lang, setLanguage, children}: Value & {children: ReactNode}) {
  const value = useMemo(() => ({lang, setLanguage}), [lang, setLanguage])
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n(): I18n {
  const {lang, setLanguage} = useContext(I18nContext)
  const t = useCallback((key: MessageKey, params?: Params) => translate(lang, key, params), [lang])
  return {lang, locale: locales[lang], t, setLanguage}
}
