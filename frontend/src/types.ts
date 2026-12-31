// Go 側の JSON 形に合わせた型（wailsjs/go/models.ts の class 型に依存しない）。
export interface MaskPattern { name: string; regex: string }
export interface Config {
  claudePath: string
  claudeRuntime: string
  wslDistro: string
  model: string
  excludedProjects: string[]
  correctionPatterns: string[]
  maskPatterns: MaskPattern[]
  timeoutSeconds: number
  dailyReportEnabled: boolean
  dailyReportTime: string
  autoSuggestEnabled: boolean
  formatVersion?: number
}
export interface AutoSuggestStatus {
  enabled: boolean; running: boolean; lastAttemptAt: string; lastError: string; hasProposal: boolean
}
export interface SettingsStatus { newerFormat: boolean; message: string }
export interface ReportInfo{ date: string; path: string }
export interface Session {
  id: string; project: string; filePath: string; cwd: string; gitBranch: string
  startedAt: string; endedAt: string
  userMsgs: number; assistantMsgs: number; toolErrors: number; corrections: number
  inputTokens: number; outputTokens: number; cacheRead: number; cacheCreate: number
}
export interface Message {
  id: number; sessionId: string; project: string; ts: string; role: string
  kind: 'text' | 'tool_use' | 'tool_result'; tool: string; text: string
  isError: boolean; isCorrection: boolean
}
export interface SessionDetail { session: Session; messages: Message[] }
export interface SearchHit { messageId: number; sessionId: string; project: string; ts: string; role: string; text: string }
export interface DailyPoint { date: string; sessions: number; messages: number }
export interface ModelStat { model: string; messages: number; inputTokens: number; outputTokens: number }
export interface ProjectStat { project: string; cwd: string; sessions: number; lastAt: string }
export interface Overview {
  sessions: number; messages: number; inputTokens: number; outputTokens: number
  corrections: number; toolErrors: number; memoryFiles: number
  daily: DailyPoint[] | null; models: ModelStat[] | null; projects: ProjectStat[] | null
}
export type TargetKind = 'global' | 'project' | 'local' | 'rule' | 'memory'
export interface Target { kind: TargetKind; path: string; label: string; exists: boolean }
export interface MemoryItem {
  target: Target; project: string; size: number; modTime: string; stale: boolean; duplicateOf: string[]
}
export interface McpServer {
  name: string; scope: string; project: string; type: string; command: string
  args: string[] | null; url: string; envKeys: string[] | null
}
export interface PluginInfo { id: string; version: string; scope: string; enabled: boolean }
export interface SkillInfo { name: string; description: string; path: string }
export interface HookInfo { event: string; matcher: string; type: string; command: string }
export interface ExtensionsReport {
  mcp: McpServer[] | null; plugins: PluginInfo[] | null; skills: SkillInfo[] | null
  hooks: HookInfo[] | null; warnings: string[] | null
}
export interface TargetContent{ target: Target; content: string; hash: string }
export interface ProposalRequest { targetPath: string; project: string; days: number; instruction: string }
export interface Proposal {
  targetPath: string; baseHash: string; original: string; output: string
  rationale: string; digest: string; jobId: string
}
export interface SkillRequest { name: string; memoryPaths: string[]; project: string; days: number; instruction: string }
export interface SkillFileProposal { path: string; absPath: string; original: string; content: string; baseHash: string }
export interface SkillProposal { name: string; dir: string; files: SkillFileProposal[]; rationale: string; jobId: string }
export interface SkillApplyFile { path: string; content: string; baseHash: string }
export interface Manifest {
  id: string; path: string; op: string; time: string; existed: boolean
  oldHash: string; newHash: string; rollbackOf?: string
}
export interface BackupEntry extends Manifest { before: string; after: string }
export interface WSLStatus { windows: boolean; supported: boolean; distros: string[]; reason: string }
export interface ClaudeStatus { found: boolean; path: string; error: string }
export interface IndexStats { Scanned: number; Ingested: number; Skipped: number; Removed: number; BrokenLines: number }

/** バックエンドのイベントを受け取るための関数の型。 */
export type EventHandler = (payload: unknown) => void

/** イベントの購読を解除するための関数の型。 */
export type Unsubscribe = () => void

/** 画面からバックエンド（Go）の操作を呼び出すためのインターフェース。 */
export interface Api {
  settings(): Promise<Config>
  settingsStatus(): Promise<SettingsStatus>
  saveSettings(c: Config): Promise<void>
  reindex(rebuild: boolean): Promise<IndexStats>
  overview(days: number): Promise<Overview>
  listProjects(): Promise<ProjectStat[]>
  listSessions(project: string, days: number, limit: number): Promise<Session[]>
  getSession(id: string): Promise<SessionDetail>
  search(q: string): Promise<SearchHit[]>
  listTargets(): Promise<Target[]>
  listMemories(): Promise<MemoryItem[]>
  listExtensions(): Promise<ExtensionsReport>
  readTarget(path: string): Promise<TargetContent>
  autoSuggestStatus(): Promise<AutoSuggestStatus>
  /**
   * 自動生成された未確認の提案を取得する。
   * @returns 未確認の提案。無ければ null
   */
  autoSuggestion(): Promise<Proposal | null>
  dismissAutoSuggestion(): Promise<void>
  buildDigest(project: string, days: number): Promise<string>
  generateProposal(req: ProposalRequest): Promise<Proposal>
  cancelGeneration(): Promise<void>
  applyProposal(path: string, content: string, baseHash: string): Promise<Manifest>
  generateSkill(req: SkillRequest): Promise<SkillProposal>
  applySkill(name: string, files: SkillApplyFile[]): Promise<Manifest[]>
  generateReport(date: string): Promise<ReportInfo>
  listReports(): Promise<ReportInfo[]>
  readReport(date: string): Promise<string>
  launchdPlist(): Promise<string>
  listBackups(): Promise<BackupEntry[]>
  getBackup(id: string): Promise<BackupEntry>
  rollback(id: string): Promise<Manifest>
  checkClaude(): Promise<ClaudeStatus>
  wslStatus(): Promise<WSLStatus>
  openDataDir(): Promise<void>
  /** アプリのバージョンを取得する。 */
  version(): Promise<string>
  /**
   * バックエンドのイベントを購読する。
   * @param name - イベント名（index:progress・index:done など）
   * @param cb - イベントを受け取る関数
   * @returns 購読を解除する関数
   */
  onEvent(name: string, cb: EventHandler): Unsubscribe
}
