import { useEffect, useMemo } from 'react'
import * as dagre from 'dagre'
import {
  Background,
  BackgroundVariant,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { GraphJSON, GraphNode } from '@shared/types'
import { cn } from '@/lib/utils'

type NodeStatus = 'idle' | 'active' | 'completed' | 'failed' | 'interrupted'

interface GraphFlowNodeData extends Record<string, unknown> {
  label: string
  description?: string
  nodeType: string
  status: NodeStatus
}

type GraphFlowNode = Node<GraphFlowNodeData, 'graphNode'>

export interface GraphCanvasProps {
  graph: GraphJSON
  activeNodeIds?: string[]
  completedNodeIds?: string[]
  failedNodeIds?: string[]
  interruptedNodeIds?: string[]
  onSubgraphClick?: (namespace: string) => void
  className?: string
}

const NODE_WIDTH = 200
const NODE_HEIGHT = 76
const MAX_EDGE_LABEL = 12

const EMPTY_IDS: string[] = []

const nodeTypes = {
  graphNode: GraphNodeCard,
}

export function GraphCanvas({
  graph,
  activeNodeIds = EMPTY_IDS,
  completedNodeIds = EMPTY_IDS,
  failedNodeIds = EMPTY_IDS,
  interruptedNodeIds = EMPTY_IDS,
  onSubgraphClick,
  className,
}: GraphCanvasProps) {
  return (
    <div className={cn('h-full min-h-0 w-full', className)}>
      <ReactFlowProvider>
        <GraphCanvasInner
          graph={graph}
          activeNodeIds={activeNodeIds}
          completedNodeIds={completedNodeIds}
          failedNodeIds={failedNodeIds}
          interruptedNodeIds={interruptedNodeIds}
          onSubgraphClick={onSubgraphClick}
        />
      </ReactFlowProvider>
    </div>
  )
}

function GraphCanvasInner({
  graph,
  activeNodeIds,
  completedNodeIds,
  failedNodeIds,
  interruptedNodeIds,
  onSubgraphClick,
}: Omit<GraphCanvasProps, 'className'>) {
  const { fitView } = useReactFlow()
  const nodesInitialized = useNodesInitialized()

  const layoutKey = useMemo(
    () =>
      `${graph.nodes.map((node) => node.id).join('|')}#${graph.edges
        .map((edge) => `${edge.source}>${edge.target}`)
        .join('|')}`,
    [graph],
  )

  const layout = useMemo(
    () =>
      buildLayout(
        graph,
        activeNodeIds ?? [],
        completedNodeIds ?? [],
        failedNodeIds ?? [],
        interruptedNodeIds ?? [],
      ),
    [
      graph,
      activeNodeIds,
      completedNodeIds,
      failedNodeIds,
      interruptedNodeIds,
    ],
  )

  const [nodes, setNodes, onNodesChange] = useNodesState<GraphFlowNode>(
    layout.nodes,
  )
  const edges = layout.edges

  useEffect(() => {
    setNodes(layout.nodes)
  }, [layout.nodes, setNodes])

  useEffect(() => {
    if (!nodesInitialized) return
    const frame = window.requestAnimationFrame(() => {
      void fitView({ padding: 0.16, duration: 200, maxZoom: 1.15 })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [layoutKey, nodesInitialized, fitView])

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      minZoom={0.2}
      maxZoom={2}
      nodesDraggable
      nodesConnectable={false}
      edgesFocusable={false}
      elementsSelectable
      zoomOnDoubleClick={false}
      deleteKeyCode={null}
      onNodeClick={(_, node) => {
        if (node.data.nodeType === 'subgraph') {
          onSubgraphClick?.(node.id)
        }
      }}
      className="bg-neutral-950"
    >
      <Background
        variant={BackgroundVariant.Dots}
        gap={22}
        size={1}
        color="#262626"
      />
    </ReactFlow>
  )
}

function GraphNodeCard({ data }: NodeProps<GraphFlowNode>) {
  const { label, description, nodeType, status } = data

  return (
    <div
      className={cn(
        'flex h-full w-full cursor-grab flex-col justify-center rounded-lg border px-3 py-1.5 text-center text-xs shadow-sm transition-colors active:cursor-grabbing',
        nodeTypeClass(nodeType),
        statusClass(status),
        nodeType === 'subgraph' && 'cursor-pointer border-dashed',
      )}
    >
      <Handle
        id="target-top"
        type="target"
        position={Position.Top}
        className="!size-1 !border-0 !bg-transparent"
      />
      <Handle
        id="target-left"
        type="target"
        position={Position.Left}
        className="!size-1 !border-0 !bg-transparent"
      />
      <Handle
        id="target-right"
        type="target"
        position={Position.Right}
        className="!size-1 !border-0 !bg-transparent"
      />
      <p className="max-w-full truncate font-medium">{label}</p>
      <p className="mt-0.5 line-clamp-2 max-w-full text-[10px] leading-tight opacity-60">
        {description || nodeType}
      </p>
      <Handle
        id="source-bottom"
        type="source"
        position={Position.Bottom}
        className="!size-1 !border-0 !bg-transparent"
      />
      <Handle
        id="source-left"
        type="source"
        position={Position.Left}
        className="!size-1 !border-0 !bg-transparent"
      />
      <Handle
        id="source-right"
        type="source"
        position={Position.Right}
        className="!size-1 !border-0 !bg-transparent"
      />
    </div>
  )
}

function shortEdgeLabel(
  text: string | null | undefined,
  max = MAX_EDGE_LABEL,
): string | undefined {
  if (!text) return undefined
  return text.length > max ? `${text.slice(0, max)}…` : text
}

function estimateLabelWidth(text: string, fontSize = 11): number {
  let width = 0
  for (const char of text) {
    width += char.charCodeAt(0) > 255 ? fontSize : fontSize * 0.6
  }
  return Math.ceil(width) + 18
}

function nodeTypeClass(nodeType: string): string {
  switch (nodeType) {
    case 'start':
      return 'border-emerald-700/60 bg-emerald-950/60 text-emerald-200'
    case 'end':
      return 'border-rose-800/60 bg-rose-950/40 text-rose-200'
    case 'subgraph':
      return 'border-sky-700/70 bg-sky-950/30 text-sky-200'
    default:
      return 'border-neutral-700 bg-neutral-900 text-neutral-200'
  }
}

function statusClass(status: NodeStatus): string {
  switch (status) {
    case 'active':
      return 'border-amber-400/80 bg-amber-950/30 text-amber-100 ring-2 ring-amber-500/20'
    case 'completed':
      return 'border-emerald-500/60 bg-emerald-950/30 text-emerald-100'
    case 'failed':
      return 'border-red-500/70 bg-red-950/40 text-red-200 ring-2 ring-red-500/20'
    case 'interrupted':
      return 'border-amber-500/70 bg-amber-950/30 text-amber-100 ring-2 ring-amber-500/20'
    default:
      return ''
  }
}

function resolveStatus(
  node: GraphNode,
  activeNodeIds: string[],
  completedNodeIds: string[],
  failedNodeIds: string[],
  interruptedNodeIds: string[],
): NodeStatus {
  const keys = [
    node.id,
    node.name,
    node.id.split(':').pop() ?? '',
    node.name.split(':').pop() ?? '',
  ]

  const matches = (ids: string[]) =>
    ids.some((id) => keys.includes(id))

  if (matches(failedNodeIds)) return 'failed'
  if (matches(interruptedNodeIds)) return 'interrupted'
  if (matches(activeNodeIds)) return 'active'
  if (matches(completedNodeIds)) return 'completed'
  return 'idle'
}

function buildLayout(
  graph: GraphJSON,
  activeNodeIds: string[],
  completedNodeIds: string[],
  failedNodeIds: string[],
  interruptedNodeIds: string[],
): { nodes: GraphFlowNode[]; edges: Edge[] } {
  const layout = new dagre.graphlib.Graph()
  layout.setDefaultEdgeLabel(() => ({}))
  layout.setGraph({
    rankdir: 'TB',
    nodesep: 64,
    ranksep: 88,
    marginx: 24,
    marginy: 24,
  })

  const nodeIds = new Set(graph.nodes.map((node) => node.id))

  for (const node of graph.nodes) {
    layout.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT })
  }
  for (const edge of graph.edges) {
    if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target)) continue
    const label = edge.conditional
      ? shortEdgeLabel(edge.label ?? '满足条件时')
      : undefined
    if (label) {
      layout.setEdge(edge.source, edge.target, {
        labelpos: 'c',
        width: estimateLabelWidth(label),
        height: 20,
      })
    } else {
      layout.setEdge(edge.source, edge.target)
    }
  }

  dagre.layout(layout)

  const nodePositions = new Map<string, { x: number; y: number }>()
  for (const node of graph.nodes) {
    const position = layout.node(node.id) as
      | { x: number; y: number }
      | undefined
    if (position) nodePositions.set(node.id, position)
  }
  const centerX =
    nodePositions.size > 0
      ? [...nodePositions.values()].reduce((sum, pos) => sum + pos.x, 0) /
        nodePositions.size
      : 0

  const nodes: GraphFlowNode[] = graph.nodes.map((node) => {
    const position = nodePositions.get(node.id)

    return {
      id: node.id,
      type: 'graphNode',
      draggable: true,
      position: {
        x: (position?.x ?? 0) - NODE_WIDTH / 2,
        y: (position?.y ?? 0) - NODE_HEIGHT / 2,
      },
      style: {
        width: NODE_WIDTH,
        height: NODE_HEIGHT,
      },
      data: {
        label: node.label ?? node.name,
        description: node.description,
        nodeType: node.type,
        status: resolveStatus(
          node,
          activeNodeIds,
          completedNodeIds,
          failedNodeIds,
          interruptedNodeIds,
        ),
      },
    }
  })

  const edges: Edge[] = graph.edges
    .filter(
      (edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target),
    )
    .map((edge, index) => {
      const sourcePos = nodePositions.get(edge.source)
      const targetPos = nodePositions.get(edge.target)
      const label = edge.conditional
        ? shortEdgeLabel(edge.label ?? '满足条件时')
        : undefined
      // 回边（如 tools -> agent 的循环）走左右侧端口，避免从底部绕一大圈穿过节点
      const isBackEdge =
        Boolean(sourcePos && targetPos) &&
        (targetPos as { y: number }).y <
          (sourcePos as { y: number }).y - 1
      const midpointX = sourcePos && targetPos
        ? (sourcePos.x + targetPos.x) / 2
        : centerX
      const side = midpointX >= centerX ? 'right' : 'left'
      const sourceHandle = isBackEdge ? `source-${side}` : 'source-bottom'
      const targetHandle = isBackEdge ? `target-${side}` : 'target-top'
      const labelWidth = label ? estimateLabelWidth(label) : 0
      const offset = isBackEdge
        ? Math.max(44, Math.ceil(labelWidth / 2) + 24)
        : 28

      return {
        id: `${edge.source}-${edge.target}-${index}`,
        source: edge.source,
        target: edge.target,
        sourceHandle,
        targetHandle,
        type: 'smoothstep',
        pathOptions: { offset, borderRadius: 12 },
        label,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 16,
          height: 16,
          color: '#737373',
        },
        style: {
          stroke: edge.conditional ? '#737373' : '#525252',
          strokeWidth: 1.5,
          strokeDasharray: edge.conditional ? '6 4' : undefined,
        },
        labelStyle: {
          fill: '#e5e5e5',
          fontSize: 11,
          fontWeight: 500,
        },
        labelBgStyle: {
          fill: '#171717',
          fillOpacity: 0.95,
          stroke: '#404040',
          strokeWidth: 1,
        },
        labelBgPadding: [6, 3],
        labelBgBorderRadius: 6,
      }
    })

  return { nodes, edges }
}
