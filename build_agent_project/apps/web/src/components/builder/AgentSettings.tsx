import { useEffect, useState, type ReactNode } from 'react'
import {
  Gauge,
  KeyRound,
  Loader2,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import type { AgentRuntimeConfig } from '@/api/runtime'
import {
  createAgentEnv,
  deleteAgentEnv,
  listAgentEnv,
  type AgentEnvInfo,
} from '@/api/env'
import { getErrorMessage } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import {
  Sheet,
  SheetBody,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { formatDateTime } from '@/lib/format'

function SettingsDrawer({
  open,
  title,
  icon,
  onClose,
  children,
}: {
  open: boolean
  title: string
  icon: ReactNode
  onClose: () => void
  children: ReactNode
}) {
  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
    >
      <SheetHeader>
        <div className="flex items-center gap-2">
          {icon}
          <SheetTitle>{title}</SheetTitle>
        </div>
        <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="关闭">
          <X className="size-4" />
        </Button>
      </SheetHeader>
      <SheetBody className="space-y-3 p-4">{children}</SheetBody>
    </Sheet>
  )
}

export function RuntimeDrawer({
  open,
  onClose,
  config,
  loading,
  saving,
  error,
  notice,
  onSave,
}: {
  open: boolean
  onClose: () => void
  config: AgentRuntimeConfig | null
  loading: boolean
  saving: boolean
  error: string | null
  notice: string | null
  onSave: (config: AgentRuntimeConfig) => void
}) {
  const defaults: AgentRuntimeConfig = {
    memory_mb: 1024,
    cpu: 2,
    max_concurrency: 2,
    idle_minutes: 30,
  }
  const [draft, setDraft] = useState<AgentRuntimeConfig>(config ?? defaults)

  useEffect(() => {
    if (config) setDraft(config)
  }, [config])

  return (
    <SettingsDrawer
      open={open}
      title="运行资源"
      icon={<Gauge className="size-4 text-neutral-400" />}
      onClose={onClose}
    >
      <Card className="bg-neutral-900/40">
        <CardHeader className="flex-row items-center justify-between gap-2 p-4">
          <div className="flex items-center gap-2">
            <CardTitle>资源上限</CardTitle>
          </div>
          <Badge variant="secondary">下次启动生效</Badge>
        </CardHeader>
        <CardContent className="space-y-3 px-4 pb-4">
          {loading ? (
            <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
              <Loader2 className="size-3 animate-spin" />
              正在读取配置…
            </p>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2">
                <Label className="block space-y-1 font-normal">
                  <span className="text-[10px] text-neutral-500">内存上限</span>
                  <Select
                    value={draft.memory_mb}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        memory_mb: Number(event.target.value),
                      }))
                    }
                    className="h-8 px-2 py-1.5 text-[11px]"
                  >
                    {[512, 1024, 2048, 4096].map((value) => (
                      <option key={value} value={value}>
                        {value >= 1024 ? `${value / 1024} GB` : `${value} MB`}
                      </option>
                    ))}
                  </Select>
                </Label>
                <Label className="block space-y-1 font-normal">
                  <span className="text-[10px] text-neutral-500">CPU 上限</span>
                  <Select
                    value={draft.cpu}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        cpu: Number(event.target.value),
                      }))
                    }
                    className="h-8 px-2 py-1.5 text-[11px]"
                  >
                    {[0.5, 1, 2, 4].map((value) => (
                      <option key={value} value={value}>
                        {value} 核
                      </option>
                    ))}
                  </Select>
                </Label>
                <Label className="block space-y-1 font-normal">
                  <span className="text-[10px] text-neutral-500">并发 run</span>
                  <Select
                    value={draft.max_concurrency}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        max_concurrency: Number(event.target.value),
                      }))
                    }
                    className="h-8 px-2 py-1.5 text-[11px]"
                  >
                    {[1, 2, 3, 5].map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </Select>
                </Label>
                <Label className="block space-y-1 font-normal">
                  <span className="text-[10px] text-neutral-500">空闲回收</span>
                  <Select
                    value={draft.idle_minutes}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        idle_minutes: Number(event.target.value),
                      }))
                    }
                    className="h-8 px-2 py-1.5 text-[11px]"
                  >
                    {[5, 15, 30, 60, 120].map((value) => (
                      <option key={value} value={value}>
                        {value} 分钟
                      </option>
                    ))}
                  </Select>
                </Label>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] text-neutral-600">
                  内存/CPU 为容器上限，并发传给 Aegra worker
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={saving}
                  onClick={() => onSave(draft)}
                >
                  {saving ? '保存中…' : '保存'}
                </Button>
              </div>
              {notice ? (
                <p className="text-[10px] text-emerald-300">{notice}</p>
              ) : null}
              {error ? <p className="text-[10px] text-red-400">{error}</p> : null}
            </>
          )}
        </CardContent>
      </Card>
    </SettingsDrawer>
  )
}

export function EnvDrawer({
  agentId,
  open,
  onClose,
}: {
  agentId?: string
  open: boolean
  onClose: () => void
}) {
  const [items, setItems] = useState<AgentEnvInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const [adding, setAdding] = useState(false)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    if (!agentId) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    listAgentEnv(agentId)
      .then((next) => {
        if (!cancelled) setItems(next)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [agentId, reloadToken, open])

  async function handleAdd() {
    if (!agentId) return
    const trimmedName = name.trim()
    if (!trimmedName || !value) {
      setError('变量名和值不能为空')
      return
    }
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(trimmedName)) {
      setError('变量名只能包含字母、数字、下划线，且不能以数字开头')
      return
    }
    setAdding(true)
    setError(null)
    setNotice(null)
    try {
      await createAgentEnv(agentId, { name: trimmedName, value })
      setName('')
      setValue('')
      setNotice(`已保存 ${trimmedName}，下次运行/自测生效。`)
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setAdding(false)
    }
  }

  async function handleDelete(envName: string) {
    if (!agentId) return
    setDeleting(envName)
    setError(null)
    setNotice(null)
    try {
      await deleteAgentEnv(agentId, envName)
      setPendingDelete(null)
      setNotice(`已删除 ${envName}，下次运行/自测生效。`)
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setDeleting(null)
    }
  }

  return (
    <SettingsDrawer
      open={open}
      title="环境变量"
      icon={<KeyRound className="size-4 text-neutral-400" />}
      onClose={onClose}
    >
      <Card className="bg-neutral-900/40">
        <CardHeader className="flex-row items-center justify-between gap-2 p-4">
          <CardTitle>Agent env</CardTitle>
          <Badge variant="secondary">加密存储 · 下次运行生效</Badge>
        </CardHeader>
        <CardContent className="space-y-3 px-4 pb-4">
          {loading ? (
            <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
              <Loader2 className="size-3 animate-spin" />
              正在读取环境变量…
            </p>
          ) : (
            <>
              {items.length === 0 ? (
                <p className="rounded-md border border-dashed border-neutral-800 px-2.5 py-3 text-center text-[10px] leading-4 text-neutral-500">
                  暂无环境变量。保存后运行时会注入容器，Agent 代码通过
                  <code className="mx-1 rounded bg-neutral-800 px-1">
                    os.getenv(&quot;KEY&quot;)
                  </code>
                  读取。
                </p>
              ) : (
                <div className="space-y-1.5">
                  {items.map((item) => (
                    <div
                      key={item.name}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-neutral-800 bg-neutral-950/40 px-2.5 py-1.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-mono text-[11px] text-neutral-200">
                          {item.name}
                        </p>
                        <p className="mt-0.5 text-[10px] text-neutral-600">
                          {item.masked} · {formatDateTime(item.updated_at)}
                        </p>
                      </div>
                      {pendingDelete === item.name ? (
                        <div className="flex items-center gap-1">
                          <Button
                            variant="destructive"
                            size="sm"
                            className="h-6 px-2 text-[10px]"
                            onClick={() => void handleDelete(item.name)}
                            disabled={deleting === item.name}
                          >
                            {deleting === item.name ? (
                              <Loader2 className="size-3 animate-spin" />
                            ) : null}
                            确认删除
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-6 px-2 text-[10px]"
                            onClick={() => setPendingDelete(null)}
                            disabled={deleting === item.name}
                          >
                            取消
                          </Button>
                        </div>
                      ) : (
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-6 px-2 text-[10px] text-neutral-400"
                          onClick={() => setPendingDelete(item.name)}
                        >
                          <Trash2 className="size-3" />
                          删除
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-2 rounded-md border border-neutral-800 bg-neutral-950/40 p-2.5">
                <p className="text-[10px] font-medium text-neutral-400">
                  新增 / 更新环境变量
                </p>
                <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)_auto] gap-2">
                  <Input
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="NAME"
                    aria-label="环境变量名"
                    className="h-8 font-mono text-[11px]"
                  />
                  <Input
                    type="password"
                    value={value}
                    onChange={(event) => setValue(event.target.value)}
                    placeholder="值"
                    autoComplete="off"
                    aria-label="环境变量值"
                    className="h-8 text-[11px]"
                  />
                  <Button
                    size="sm"
                    className="h-8"
                    onClick={() => void handleAdd()}
                    disabled={adding}
                  >
                    {adding ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <Plus className="size-3.5" />
                    )}
                    保存
                  </Button>
                </div>
                <p className="text-[10px] leading-4 text-neutral-600">
                  值不会回显。也可以在 Builder 对话里让 Builder 用{' '}
                  <code className="rounded bg-neutral-800 px-1">
                    scripts/platform_env.mjs
                  </code>{' '}
                  设置。
                </p>
              </div>

              {notice ? (
                <p className="text-[10px] text-emerald-300">{notice}</p>
              ) : null}
              {error ? (
                <p className="break-words text-[10px] text-red-400">{error}</p>
              ) : null}
            </>
          )}
        </CardContent>
      </Card>
    </SettingsDrawer>
  )
}
