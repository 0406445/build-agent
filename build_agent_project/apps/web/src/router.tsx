import { createBrowserRouter, Navigate, useParams } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { AgentsPage } from '@/pages/AgentsPage'
import { BuilderPage } from '@/pages/BuilderPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { RunChatPage } from '@/pages/RunChatPage'
import { RunDetailPage } from '@/pages/RunDetailPage'
import { RunsPage } from '@/pages/RunsPage'
import { SettingsPage } from '@/pages/SettingsPage'

function LegacyPanelRedirect({ panel }: { panel: string }) {
  const { agentId } = useParams<{ agentId: string }>()
  return <Navigate to={`/agents/${agentId ?? ''}/builder?panel=${panel}`} replace />
}

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/agents" replace /> },
      { path: 'agents', element: <AgentsPage /> },
      { path: 'agents/:agentId/builder', element: <BuilderPage /> },
      {
        path: 'agents/:agentId/graph',
        element: <LegacyPanelRedirect panel="graph" />,
      },
      {
        path: 'agents/:agentId/tools',
        element: <LegacyPanelRedirect panel="tools" />,
      },
      { path: 'agents/:agentId/run', element: <RunChatPage /> },
      {
        path: 'agents/:agentId/versions',
        element: <LegacyPanelRedirect panel="versions" />,
      },
      { path: 'projects', element: <Navigate to="/agents" replace /> },
      { path: 'projects/:projectId', element: <Navigate to="/agents" replace /> },
      { path: 'runs', element: <RunsPage /> },
      { path: 'runs/:runId', element: <RunDetailPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
