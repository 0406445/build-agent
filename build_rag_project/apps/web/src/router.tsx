import { createBrowserRouter, Navigate } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { BuildPage } from '@/pages/BuildPage'
import { KbDetailPage } from '@/pages/KbDetailPage'
import { KbsPage } from '@/pages/KbsPage'
import { NotFoundPage } from '@/pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/kbs" replace /> },
      { path: 'kbs', element: <KbsPage /> },
      { path: 'kbs/:kbId', element: <KbDetailPage /> },
      { path: 'kbs/:kbId/build', element: <BuildPage /> },
      { path: 'agents', element: <Navigate to="/kbs" replace /> },
      { path: 'agents/:agentId/chat', element: <Navigate to="/kbs" replace /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
