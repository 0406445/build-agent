import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  ChevronRight,
  Expand,
  Network,
  RefreshCw,
  Workflow,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type { GraphJSON } from '@shared/types'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { getDraftGraph } from '@/api/graph'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { GraphCanvas } from '@/components/graph/GraphCanvas'
import { AgentIdentity } from '@/components/layout/AgentIdentity'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

export function GraphPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const [graph, setGraph] = useState<GraphJSON | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [noGraph, setNoGraph] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)
  const [namespace, setNamespace] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
  if (!agentId) {
      setLoading(false)
      setError('缺少 Agent ID')
      return
    }

    let cancelled = false
    setLoading(true)
    setError(null)
    setNoGraph(false)
    setGraph(null)
    setNamespace(null)
    setExpanded(false)

    getDraftGraph(agentId)
      .then((response) => {
        if (!cancelled) setGraph(response.graph_json)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (err instanceof ApiClientError && err.status === 422) {
          setNoGraph(true)
        } else {
          setError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId, reloadToken])

  const view = useMemo(() => {
    if (!graph) return null
    if (namespace && graph.subgraphs[namespace]) {
      return {
        graph: {
          nodes: graph.subgraphs[namespace].nodes,
          edges: graph.subgraphs[namespace].edges,
          subgraphs: {},
        },
        label: namespace,
      }
    }
    if (expanded) {
      return { graph: expandAllSubgraphs(graph), label: '展开全部' }
    }
    return { graph: mainGraph(graph), label: '主图' }
  }, [graph, namespace, expanded])

  const conditions = useMemo(() => {
    if (!view) return []
    const labels = new Map(
      view.graph.nodes.map((node) => [node.id, node.label ?? node.name]),
    )
    return view.graph.edges
      .filter((edge) => edge.conditional && Boolean(edge.label))
      .map((edge, index) => ({
        key: `${edge.source}-${edge.target}-${index}`,
        from: labels.get(edge.source) ?? edge.source,
        to: labels.get(edge.target) ?? edge.target,
        label: edge.label ?? '',
        description: edge.description ?? '',
      }))
  }, [view])

  const hasSubgraphs = Boolean(
    graph && Object.keys(graph.subgraphs).length > 0,
  )
  const nodeCount = view?.graph.nodes.length ?? 0
  const conditionalCount =
    view?.graph.edges.filter((edge) => edge.conditional).length ?? 0

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  function showMain() {
    setNamespace(null)
    setExpanded(false)
  }

  function handleSubgraphClick(target: string) {
    if (!graph) return
    const key =
      target in graph.subgraphs
        ? target
        : Object.keys(graph.subgraphs).find(
            (item) => target.endsWith(`:${item}`) || target === item,
          )

    if (key) {
      setNamespace(key)
      setExpanded(false)
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-12 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-neutral-800 px-4 py-2">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            to="/agents"
            className="inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-300"
          >
            <ArrowLeft className="size-3.5" />
            返回
          </Link>
          <span className="h-4 w-px bg-neutral-800" />
          <AgentIdentity agentId={agentId} />
        </div>
        <AgentTabs agentId={agentId ?? ''} />
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Workflow className="size-4 text-neutral-400" />
            <h1 className="text-sm font-medium text-neutral-200">流程图</h1>
            <Badge variant="outline">只读</Badge>
            {graph ? (
              <>
                <span className="text-[11px] text-neutral-600">
                  {nodeCount} 个节点 · {conditionalCount} 条条件边
                </span>
              </>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setExpanded(true)
                setNamespace(null)
              }}
              disabled={!hasSubgraphs || expanded}
            >
              <Expand className="size-3.5" />
              展开全部
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={showMain}
              disabled={!expanded && !namespace}
            >
              只看主图
            </Button>
            <Button variant="outline" size="sm" onClick={refresh}>
              <RefreshCw className="size-3.5" />
              刷新
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs text-neutral-500">
          <Button
            variant="ghost"
            size="sm"
            onClick={showMain}
            className="h-auto px-1.5 py-0.5 text-xs font-normal text-neutral-500 hover:bg-neutral-900 hover:text-neutral-300"
          >
            主图
          </Button>
          {namespace ? (
            <>
              <ChevronRight className="size-3 text-neutral-700" />
              <span className="rounded bg-neutral-800 px-1.5 py-0.5 text-neutral-200">
                {namespace}
              </span>
              <Button
                variant="ghost"
                size="sm"
                className="ml-1 h-6 px-2 text-[10px]"
                onClick={showMain}
              >
                返回主图
              </Button>
            </>
          ) : expanded ? (
            <>
              <ChevronRight className="size-3 text-neutral-700" />
              <span className="rounded bg-neutral-800 px-1.5 py-0.5 text-neutral-200">
                展开全部
              </span>
            </>
          ) : null}
        </div>

        <div className="relative flex min-h-0 flex-1 overflow-hidden rounded-xl border border-neutral-800 bg-neutral-950">
          {loading ? (
            <div className="w-full p-4">
              <LoadingState label="正在加载流程图…" />
            </div>
          ) : noGraph ? (
            <div className="flex w-full flex-col items-center justify-center gap-4 px-6 text-center">
              <div className="flex size-14 items-center justify-center rounded-2xl border border-neutral-800 bg-neutral-900">
                <Network className="size-7 text-neutral-500" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-base font-medium text-neutral-200">
                  暂无流程图
                </h2>
                <p className="mx-auto max-w-md text-xs leading-5 text-neutral-500">
                  当前草稿还没有可用图谱。请先到 Builder 完成需求确认并构建草稿。
                </p>
              </div>
              <Button asChild variant="outline" size="sm" className="font-normal text-neutral-300">
                <Link to={`/agents/${agentId ?? ''}/builder`}>
                  去 Builder 构建
                  <ChevronRight className="size-3.5" />
                </Link>
              </Button>
            </div>
          ) : error ? (
            <div className="w-full p-4">
              <ErrorState message={error} onRetry={refresh} />
            </div>
          ) : view ? (
            <GraphCanvas
              graph={view.graph}
              onSubgraphClick={handleSubgraphClick}
            />
          ) : null}

          {view && !loading && !error ? (
            <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-3 rounded-md border border-neutral-800 bg-neutral-950/85 px-3 py-1.5 text-[11px] text-neutral-500">
              <Legend color="bg-emerald-950 border-emerald-700" label="开始" />
              <Legend color="bg-neutral-900 border-neutral-700" label="处理步骤" />
              <Legend color="bg-sky-950 border-sky-700" label="子流程" />
              <Legend color="bg-rose-950 border-rose-800" label="结束" />
              <span className="text-neutral-700">|</span>
              <span>条件边虚线</span>
              <span className="text-neutral-700">|</span>
              <span>可拖动节点调整位置</span>
            </div>
          ) : null}
        </div>

        {view && !loading && !error && conditions.length > 0 ? (
          <div className="rounded-xl border border-neutral-800 bg-neutral-950/60 p-3">
            <h3 className="text-xs font-medium text-neutral-300">分支条件</h3>
            <ul className="mt-2 space-y-1.5">
              {conditions.map((item) => (
                <li key={item.key} className="text-[11px] leading-5 text-neutral-500">
                  <span className="text-neutral-300">{item.from}</span>
                  <span className="mx-1.5 text-neutral-600">→</span>
                  <span className="text-neutral-300">{item.to}</span>
                  <span className="mx-1.5 text-neutral-600">：</span>
                  {item.label}
                  {item.description ? (
                    <span className="ml-1 text-neutral-600">（{item.description}）</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  )
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`inline-block size-2.5 rounded-sm border ${color}`} />
      {label}
    </span>
  )
}

function mainGraph(graph: GraphJSON): GraphJSON {
  const nodes = graph.nodes.filter((node) => !node.parent)
  const ids = new Set(nodes.map((node) => node.id))
  return {
    nodes,
    edges: graph.edges.filter(
      (edge) => ids.has(edge.source) && ids.has(edge.target),
    ),
    subgraphs: graph.subgraphs,
  }
}

function expandAllSubgraphs(graph: GraphJSON): GraphJSON {
  const nodes = graph.nodes.map((node) => ({
    ...node,
    name: node.parent ? `${node.parent} / ${node.name}` : node.name,
  }))
  const edges = graph.edges.map((edge) => ({ ...edge }))
  const known = new Set(nodes.map((node) => node.id))

  for (const [namespace, subgraph] of Object.entries(graph.subgraphs)) {
    for (const node of subgraph.nodes) {
      const id = normalizeId(node.id, namespace)
      if (known.has(id)) continue
      nodes.push({
        ...node,
        id,
        name: `${namespace} / ${node.name}`,
        parent: namespace,
      })
      known.add(id)
    }

    for (const edge of subgraph.edges) {
      const source = normalizeId(edge.source, namespace)
      const target = normalizeId(edge.target, namespace)
      if (!known.has(source) || !known.has(target)) continue
      edges.push({ ...edge, source, target })
    }

    const anchor =
      subgraph.nodes.find((node) => node.type === 'start') ?? subgraph.nodes[0]
    if (anchor && known.has(namespace)) {
      edges.push({
        source: namespace,
        target: normalizeId(anchor.id, namespace),
        conditional: true,
        data: 'subgraph',
      })
    }
  }

  return { nodes, edges, subgraphs: graph.subgraphs }
}

function normalizeId(id: string, namespace: string): string {
  return id.startsWith(`${namespace}:`) ? id : `${namespace}:${id}`
}
