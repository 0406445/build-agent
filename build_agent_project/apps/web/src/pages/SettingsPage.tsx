import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react'
import { ApiClientError, clearApiToken, getApiToken, getErrorMessage, setApiToken } from '@/api/client'
import {
  createSecret,
  deleteSecret,
  getAvailableModels,
  getModelSettings,
  listSecrets,
  saveModelSettings,
  testModelSettings,
  type AvailableModel,
  type ModelSettings,
  type ModelTestResult,
  type SecretInfo,
} from '@/api/settings'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { formatDateTime } from '@/lib/format'

const SELECT_CLASS =
  'flex h-9 w-full rounded-md border border-neutral-800 bg-neutral-950/60 px-3 py-1 text-sm text-neutral-100 shadow-sm outline-none transition-colors focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800 disabled:cursor-not-allowed disabled:opacity-50'

const PROVIDER_BASE_URLS: Record<string, string[]> = {
  ollama: ['https://ollama.com', 'http://localhost:11434'],
  openai: ['https://api.openai.com/v1'],
}

function uniqueStrings(values: string[]): string[] {
  return Array.from(new Set(values.filter(Boolean)))
}

function modelLabel(id: string, models: AvailableModel[]): string {
  const match = models.find((item) => item.id === id)
  if (match?.name && match.name !== id) return `${match.name} (${id})`
  return id
}

export function SettingsPage() {
  const [reloadToken, setReloadToken] = useState(0)

  const [model, setModel] = useState<ModelSettings | null>(null)
  const [modelLoading, setModelLoading] = useState(true)
  const [modelError, setModelError] = useState<string | null>(null)
  const [modelNotReady, setModelNotReady] = useState(false)

  const [baseUrl, setBaseUrl] = useState('')
  const [modelName, setModelName] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<ModelTestResult | null>(null)
  const [modelNotice, setModelNotice] = useState<string | null>(null)
  const [provider, setProvider] = useState('')
  const [availableProvider, setAvailableProvider] = useState('')
  const [availableModels, setAvailableModels] = useState<AvailableModel[]>([])
  const [availableLoading, setAvailableLoading] = useState(true)
  const [availableError, setAvailableError] = useState<string | null>(null)
  const [customModel, setCustomModel] = useState(false)

  const [tokenInput, setTokenInput] = useState('')
  const [hasToken, setHasToken] = useState(() => Boolean(getApiToken()))
  const [tokenNotice, setTokenNotice] = useState<string | null>(null)

  const [secrets, setSecrets] = useState<SecretInfo[]>([])
  const [secretsLoading, setSecretsLoading] = useState(true)
  const [secretsError, setSecretsError] = useState<string | null>(null)
  const [secretsNotReady, setSecretsNotReady] = useState(false)
  const [newName, setNewName] = useState('')
  const [newValue, setNewValue] = useState('')
  const [adding, setAdding] = useState(false)
  const [secretError, setSecretError] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setModelLoading(true)
    setSecretsLoading(true)
    setModelError(null)
    setSecretsError(null)
    setModelNotReady(false)
    setSecretsNotReady(false)
    setAvailableLoading(true)
    setAvailableError(null)

    getModelSettings()
      .then((value) => {
        if (cancelled) return
        setModel(value)
        setBaseUrl(value.base_url)
        setModelName(value.model)
        setProvider(value.provider)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (
          err instanceof ApiClientError &&
          (err.status === 404 || err.status === 502)
        ) {
          setModelNotReady(true)
        } else {
          setModelError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!cancelled) setModelLoading(false)
      })

    getAvailableModels()
      .then((value) => {
        if (cancelled) return
        setAvailableProvider(value.provider)
        setAvailableModels(value.models)
        setProvider((prev) => prev || value.provider)
        setModelName((prev) => prev || value.models[0]?.id || '')
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setAvailableError(
            err instanceof ApiClientError &&
              (err.status === 404 || err.status === 502)
              ? '可用模型接口未就绪，可手动输入模型名。'
              : getErrorMessage(err),
          )
        }
      })
      .finally(() => {
        if (!cancelled) setAvailableLoading(false)
      })

    listSecrets()
      .then((value) => {
        if (!cancelled) setSecrets(value)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (
          err instanceof ApiClientError &&
          (err.status === 404 || err.status === 502)
        ) {
          setSecretsNotReady(true)
        } else {
          setSecretsError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!cancelled) setSecretsLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [reloadToken])

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  function modelPayload() {
    return {
      base_url: baseUrl.trim(),
      model: modelName.trim(),
      ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
    }
  }

  async function handleSaveModels() {
    if (!baseUrl.trim() || !modelName.trim()) {
      setModelNotice(null)
      setModelError('Base URL 与模型名不能为空')
      return
    }

    setSaving(true)
    setModelError(null)
    setModelNotice(null)
    try {
      const value = await saveModelSettings(modelPayload())
      setModel(value)
      setApiKey('')
      setModelNotice('模型配置已保存')
    } catch (err: unknown) {
      setModelError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  async function handleTestModels() {
    setTesting(true)
    setModelError(null)
    setTestResult(null)
    try {
      const result = await testModelSettings(modelPayload())
      setTestResult(result)
    } catch (err: unknown) {
      setModelError(getErrorMessage(err))
    } finally {
      setTesting(false)
    }
  }

  async function handleAddSecret() {
    if (!newName.trim() || !newValue) {
      setSecretError('名称与值不能为空')
      return
    }

    setAdding(true)
    setSecretError(null)
    try {
      await createSecret({ name: newName.trim(), value: newValue })
      setNewName('')
      setNewValue('')
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setSecretError(getErrorMessage(err))
    } finally {
      setAdding(false)
    }
  }

  async function handleDeleteSecret(name: string) {
    setDeleting(name)
    setSecretError(null)
    try {
      await deleteSecret(name)
      setPendingDelete(null)
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setSecretError(getErrorMessage(err))
    } finally {
      setDeleting(null)
    }
  }

  function handleProviderChange(nextProvider: string) {
    setProvider(nextProvider)
    setCustomModel(false)
    setModelName('')
    setTestResult(null)
    const defaults = PROVIDER_BASE_URLS[nextProvider] ?? []
    if (defaults[0]) setBaseUrl(defaults[0])
    setAvailableLoading(true)
    setAvailableError(null)

    void getAvailableModels()
      .then((value) => {
        setAvailableProvider(value.provider)
        setAvailableModels(value.models)
        setModelName(value.models[0]?.id ?? '')
      })
      .catch((err: unknown) => {
        setAvailableError(
          err instanceof ApiClientError &&
            (err.status === 404 || err.status === 502)
            ? '可用模型接口未就绪，可手动输入模型名。'
            : getErrorMessage(err),
        )
      })
      .finally(() => {
        setAvailableLoading(false)
      })
  }

  function handleSaveToken() {
    const value = tokenInput.trim()
    if (!value) return
    setApiToken(value)
    setTokenInput('')
    setHasToken(true)
    setTokenNotice('API Token 已保存到 localStorage')
  }

  function handleClearToken() {
    clearApiToken()
    setTokenInput('')
    setHasToken(false)
    setTokenNotice('API Token 已清除，后续请求不携带 X-API-Key')
  }

  const providerOptions = uniqueStrings([
    provider,
    availableProvider,
    model?.provider ?? '',
  ])
  const baseUrlOptions = uniqueStrings([
    ...(PROVIDER_BASE_URLS[provider] ?? []),
    baseUrl,
    model?.base_url ?? '',
  ])
  const modelOptions = uniqueStrings([
    ...availableModels.map((item) => item.id),
    modelName,
  ])

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="设置"
        description="配置 Builder / Agent 使用的模型与密钥。密钥只显示 masked 值。"
        actions={
          <Button variant="outline" size="sm" onClick={refresh}>
            刷新
          </Button>
        }
      />

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
                  <Cpu className="size-3.5 text-neutral-400" />
                </div>
                <CardTitle>模型</CardTitle>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant="outline">{model?.provider ?? 'ollama'}</Badge>
                <Badge variant={model?.has_key ? 'success' : 'warning'}>
                  {model?.has_key ? '已配置密钥' : '未配置密钥'}
                </Badge>
              </div>
            </div>
            <CardDescription>
              Builder Chat 与 Agent 默认使用的模型配置。
            </CardDescription>
          </CardHeader>
          <CardContent>
            {modelLoading ? (
              <LoadingInline label="正在加载模型配置…" />
            ) : modelNotReady ? (
              <NotReady
                title="设置接口未就绪"
                description="后端暂未提供模型设置接口（404/502）。接口就绪后刷新即可。"
              />
            ) : modelError && !model ? (
              <ErrorState message={modelError} onRetry={refresh} />
            ) : (
              <div className="space-y-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor="settings-provider"
                    className="text-xs font-medium text-neutral-400"
                  >
                    Provider
                  </label>
                  <select
                    id="settings-provider"
                    value={provider}
                    onChange={(event) =>
                      handleProviderChange(event.target.value)
                    }
                    className={SELECT_CLASS}
                  >
                    {providerOptions.length === 0 ? (
                      <option value="">默认</option>
                    ) : (
                      providerOptions.map((item) => (
                        <option key={item} value={item}>
                          {item}
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="settings-base-url"
                    className="text-xs font-medium text-neutral-400"
                  >
                    Base URL
                  </label>
                  <Input
                    id="settings-base-url"
                    value={baseUrl}
                    onChange={(event) => setBaseUrl(event.target.value)}
                    placeholder="https://ollama.com"
                    list="settings-base-urls"
                  />
                  <datalist id="settings-base-urls">
                    {baseUrlOptions.map((item) => (
                      <option key={item} value={item} />
                    ))}
                  </datalist>
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="settings-model"
                    className="text-xs font-medium text-neutral-400"
                  >
                    默认模型
                  </label>
                  {availableModels.length > 0 && !customModel ? (
                    <select
                      id="settings-model"
                      value={modelName}
                      onChange={(event) => {
                        const value = event.target.value
                        if (value === '__custom__') {
                          setCustomModel(true)
                          setModelName('')
                        } else {
                          setCustomModel(false)
                          setModelName(value)
                        }
                      }}
                      className={SELECT_CLASS}
                    >
                      {modelOptions.map((item) => (
                        <option key={item} value={item}>
                          {modelLabel(item, availableModels)}
                        </option>
                      ))}
                      <option value="__custom__">自定义…</option>
                    </select>
                  ) : (
                    <div className="flex gap-2">
                      <Input
                        id="settings-model"
                        value={modelName}
                        onChange={(event) =>
                          setModelName(event.target.value)
                        }
                        placeholder="例如 gpt-oss:120b"
                      />
                      {availableModels.length > 0 ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setCustomModel(false)}
                        >
                          从列表选择
                        </Button>
                      ) : null}
                    </div>
                  )}
                  {availableLoading ? (
                    <p className="text-[10px] text-neutral-600">
                      正在加载可用模型…
                    </p>
                  ) : availableError ? (
                    <p className="text-[10px] text-amber-500/80">
                      {availableError}
                    </p>
                  ) : (
                    <p className="text-[10px] leading-4 text-neutral-600">
                      可用模型：
                      {availableModels.length > 0
                        ? availableModels
                            .map((item) => item.name ?? item.id)
                            .join(' / ')
                        : '无'}
                    </p>
                  )}
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="settings-api-key"
                    className="text-xs font-medium text-neutral-400"
                  >
                    API Key
                  </label>
                  <Input
                    id="settings-api-key"
                    type="password"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    placeholder={
                      model?.has_key ? '已配置，留空保持不变' : '尚未配置'
                    }
                    autoComplete="off"
                  />
                </div>

                {modelNotice ? (
                  <p className="flex items-center gap-1.5 text-xs text-emerald-400">
                    <CheckCircle2 className="size-3.5" />
                    {modelNotice}
                  </p>
                ) : null}
                {modelError ? (
                  <p className="break-words text-xs text-red-400">
                    {modelError}
                  </p>
                ) : null}

                {testResult ? (
                  <div
                    className={
                      testResult.ok
                        ? 'rounded-lg border border-emerald-900/40 bg-emerald-950/10 px-3 py-2 text-xs text-emerald-300'
                        : 'rounded-lg border border-red-900/40 bg-red-950/10 px-3 py-2 text-xs text-red-300'
                    }
                  >
                    <div className="flex items-center gap-2">
                      {testResult.ok ? (
                        <CheckCircle2 className="size-3.5" />
                      ) : (
                        <XCircle className="size-3.5" />
                      )}
                      <span>{testResult.ok ? '连接成功' : '连接失败'}</span>
                      <span className="ml-auto font-mono text-[10px] opacity-70">
                        {testResult.latency_ms} ms
                      </span>
                    </div>
                    {testResult.error ? (
                      <p className="mt-1 break-words text-[11px] opacity-80">
                        {testResult.error}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                <div className="flex justify-end gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleTestModels()}
                    disabled={testing || saving}
                  >
                    {testing ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : null}
                    测试连接
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => void handleSaveModels()}
                    disabled={saving || testing}
                  >
                    {saving ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <Save className="size-3.5" />
                    )}
                    保存
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
                  <KeyRound className="size-3.5 text-neutral-400" />
                </div>
                <CardTitle>全局密钥 / Env</CardTitle>
              </div>
              <Badge variant="warning">仅显示 masked</Badge>
            </div>
            <CardDescription>
              管理全局密钥与环境变量；除 model.* 外，保存后会注入所有 Agent 运行时环境变量（同名时 Agent 级 env 优先）。值不会回显。
            </CardDescription>
          </CardHeader>
          <CardContent>
            {secretsLoading ? (
              <LoadingInline label="正在加载密钥…" />
            ) : secretsNotReady ? (
              <NotReady
                title="密钥接口未就绪"
                description="后端暂未提供 secrets 接口（404/502）。接口就绪后刷新即可。"
              />
            ) : secretsError && secrets.length === 0 ? (
              <ErrorState message={secretsError} onRetry={refresh} />
            ) : (
              <div className="space-y-4">
                {secrets.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-neutral-800 px-3 py-6 text-center text-xs text-neutral-600">
                    暂无密钥。
                  </p>
                ) : (
                  <div className="space-y-2">
                    {secrets.map((secret) => (
                      <div
                        key={secret.name}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-neutral-800 bg-neutral-950/40 px-3 py-2"
                      >
                        <div className="min-w-0">
                          <p className="truncate font-mono text-xs text-neutral-200">
                            {secret.name}
                          </p>
                          <p className="mt-0.5 text-[10px] text-neutral-600">
                            {secret.masked} · {formatDateTime(secret.updated_at)}
                          </p>
                        </div>
                        {pendingDelete === secret.name ? (
                          <div className="flex items-center gap-1">
                            <Button
                              variant="destructive"
                              size="sm"
                              onClick={() =>
                                void handleDeleteSecret(secret.name)
                              }
                              disabled={deleting === secret.name}
                            >
                              {deleting === secret.name ? (
                                <Loader2 className="size-3 animate-spin" />
                              ) : null}
                              确认删除
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setPendingDelete(null)}
                              disabled={deleting === secret.name}
                            >
                              取消
                            </Button>
                          </div>
                        ) : (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setPendingDelete(secret.name)}
                          >
                            <Trash2 className="size-3.5" />
                            删除
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-2 rounded-lg border border-neutral-800 bg-neutral-950/40 p-3">
                  <p className="text-xs font-medium text-neutral-300">
                    新增密钥
                  </p>
                  <div className="grid gap-2 sm:grid-cols-[1fr_1.4fr_auto]">
                    <Input
                      value={newName}
                      onChange={(event) => setNewName(event.target.value)}
                      placeholder="名称，如 OLLAMA_API_KEY"
                      aria-label="密钥名称"
                    />
                    <Input
                      type="password"
                      value={newValue}
                      onChange={(event) => setNewValue(event.target.value)}
                      placeholder="值"
                      autoComplete="off"
                      aria-label="密钥值"
                    />
                    <Button
                      size="sm"
                      onClick={() => void handleAddSecret()}
                      disabled={adding}
                    >
                      {adding ? (
                        <Loader2 className="size-3.5 animate-spin" />
                      ) : (
                        <Plus className="size-3.5" />
                      )}
                      添加
                    </Button>
                  </div>
                  {secretError ? (
                    <p className="break-words text-xs text-red-400">
                      {secretError}
                    </p>
                  ) : null}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
                <ShieldCheck className="size-3.5 text-neutral-400" />
              </div>
              <CardTitle>API Token</CardTitle>
            </div>
            <Badge variant={hasToken ? 'success' : 'secondary'}>
              {hasToken ? '已配置' : '未配置'}
            </Badge>
          </div>
          <CardDescription>
            可选的 X-API-Key。只保存在浏览器 localStorage，不回显明文，也不会提交到设置接口。
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-64 flex-1 space-y-1.5">
              <label
                htmlFor="settings-api-token"
                className="text-xs font-medium text-neutral-400"
              >
                X-API-Key
              </label>
              <Input
                id="settings-api-token"
                type="password"
                value={tokenInput}
                onChange={(event) => setTokenInput(event.target.value)}
                placeholder={
                  hasToken
                    ? '已配置，输入新 token 可覆盖'
                    : '留空 = 不启用鉴权'
                }
                autoComplete="off"
              />
            </div>
            <Button
              size="sm"
              onClick={handleSaveToken}
              disabled={!tokenInput.trim()}
            >
              <Save className="size-3.5" />
              保存 Token
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={handleClearToken}
              disabled={!hasToken}
            >
              <Trash2 className="size-3.5" />
              清除
            </Button>
          </div>
          {tokenNotice ? (
            <p className="text-[11px] text-emerald-400">{tokenNotice}</p>
          ) : null}
          <p className="text-[11px] leading-5 text-neutral-600">
            保存后所有 /api 请求会自动携带 X-API-Key；留空表示后端未启用鉴权。
          </p>
        </CardContent>
      </Card>

      <p className="mt-4 text-[11px] leading-5 text-neutral-600">
        密钥只用于本地后端配置，不会写入仓库。前端只展示 masked 值。
      </p>
    </div>
  )
}

function LoadingInline({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-xs text-neutral-500">
      <Loader2 className="size-4 animate-spin" />
      {label}
    </div>
  )
}

function NotReady({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <div className="rounded-lg border border-dashed border-neutral-800 bg-neutral-900/30 px-4 py-8 text-center">
      <p className="text-sm font-medium text-neutral-300">{title}</p>
      <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-neutral-500">
        {description}
      </p>
    </div>
  )
}
