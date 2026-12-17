import { createBrowserRouter, Navigate } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { AgentsPage } from '@/pages/AgentsPage'
import { BuilderPage } from '@/pages/BuilderPage'
import { GraphPage } from '@/pages/GraphPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { RunChatPage } from '@/pages/RunChatPage'
import { RunDetailPage } from '@/pages/RunDetailPage'
import { RunsPage } from '@/pages/RunsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { ToolsPage } from '@/pages/ToolsPage'
import { VersionsPage } from '@/pages/VersionsPage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/agents" replace /> },
      { path: 'agents', element: <AgentsPage /> },
      { path: 'agents/:agentId/builder', element: <BuilderPage /> },
      { path: 'agents/:agentId/graph', element: <GraphPage /> },
      { path: 'agents/:agentId/tools', element: <ToolsPage /> },
      { path: 'agents/:agentId/run', element: <RunChatPage /> },
      { path: 'agents/:agentId/versions', element: <VersionsPage /> },
      { path: 'projects', element: <Navigate to="/agents" replace /> },
      { path: 'projects/:projectId', element: <Navigate to="/agents" replace /> },
      { path: 'runs', element: <RunsPage /> },
      { path: 'runs/:runId', element: <RunDetailPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
