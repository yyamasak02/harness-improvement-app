import {act, render, screen} from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {api} from './api'
import {Busy, Icon, Loading, LoadingButton, Spinner, UpdateBanner} from './components'

test('Loading は status として通知され、スピナーは装飾（aria-hidden）', () => {
  render(<Loading />)
  const status = screen.getByRole('status')
  expect(status).toHaveAttribute('aria-busy', 'true')
  expect(status).toHaveAttribute('aria-live', 'polite')
  expect(status).toHaveTextContent('読み込み中…')
  expect(screen.getByTestId('spinner')).toHaveAttribute('aria-hidden', 'true')
})

test('Busy は文言を status として出す', () => {
  render(<Busy label="生成中…" />)
  expect(screen.getByRole('status')).toHaveTextContent('生成中…')
})

test('LoadingButton は実行中に無効化・aria-busy・スピナー・実行中の文言を出す', () => {
  const {rerender} = render(<LoadingButton busy={false} busyLabel="実行中…">実行</LoadingButton>)
  const idle = screen.getByRole('button', {name: '実行'})
  expect(idle).toBeEnabled()
  expect(idle).not.toHaveAttribute('aria-busy')
  expect(screen.queryByTestId('spinner')).toBeNull()

  rerender(<LoadingButton busy busyLabel="実行中…">実行</LoadingButton>)
  const busy = screen.getByRole('button', {name: '実行中…'})
  expect(busy).toBeDisabled()
  expect(busy).toHaveAttribute('aria-busy', 'true')
  expect(screen.getByTestId('spinner')).toBeInTheDocument()
})

test('LoadingButton は busyLabel が無ければラベルを保ち、disabled も尊重する', () => {
  const {rerender} = render(<LoadingButton busy disabled={false}>実行</LoadingButton>)
  expect(screen.getByRole('button', {name: '実行'})).toBeDisabled()
  rerender(<LoadingButton busy={false} disabled>実行</LoadingButton>)
  expect(screen.getByRole('button', {name: '実行'})).toBeDisabled()
})

test('Spinner は className を受け取る', () => {
  render(<Spinner className="x" />)
  expect(screen.getByTestId('spinner')).toHaveClass('x')
})

test('Icon は装飾（aria-hidden）の SVG を描画する', () => {
  const {container} = render(<Icon name="home" className="x" />)
  const svg = container.querySelector('svg')!
  expect(svg).toHaveAttribute('aria-hidden', 'true')
  expect(svg).toHaveClass('x')
  expect(svg.querySelector('path')).toHaveAttribute('d')
})

describe('UpdateBanner', () => {
  afterEach(() => vi.restoreAllMocks())
  const status = (latest: {version: string; url: string} | null) => ({enabled: true, current: '0.1.0', lastCheckedAt: '', lastError: '', latest})

  test('新しい版が無ければ何も出さない', async () => {
    const spy = vi.spyOn(api, 'updateStatus').mockResolvedValue(status(null))
    const {container} = render(<UpdateBanner />)
    await act(async () => { await spy.mock.results[0].value })
    expect(container).toBeEmptyDOMElement()
  })

  test('新しい版を案内し、開く・閉じるができる', async () => {
    vi.spyOn(api, 'updateStatus').mockResolvedValue(status({version: 'v0.2.0', url: 'u'}))
    const open = vi.spyOn(api, 'openUpdatePage').mockResolvedValue()
    render(<UpdateBanner />)
    expect(await screen.findByText(/新しいバージョン（v0.2.0）があります/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', {name: 'Release ページを開く'}))
    expect(open).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', {name: '閉じる'}))
    expect(screen.queryByText(/新しいバージョン/)).not.toBeInTheDocument()
  })

  test('起動時の確認のイベントで案内を出す', async () => {
    vi.spyOn(api, 'updateStatus').mockResolvedValue(status(null))
    let emit: (p: unknown) => void = () => undefined
    const off = vi.fn()
    vi.spyOn(api, 'onEvent').mockImplementation((name, cb) => { if (name === 'update:available') emit = cb; return off })
    const {unmount} = render(<UpdateBanner />)
    act(() => emit(status({version: 'v0.3.0', url: 'u'})))
    expect(await screen.findByText(/v0.3.0/)).toBeInTheDocument()
    unmount()
    expect(off).toHaveBeenCalled()
  })

  test('状態の取得に失敗しても何も出さない', async () => {
    const spy = vi.spyOn(api, 'updateStatus').mockRejectedValue(new Error('x'))
    const {container} = render(<UpdateBanner />)
    await act(async () => { await spy.mock.results[0].value.catch(() => undefined) })
    expect(container).toBeEmptyDOMElement()
  })
})
