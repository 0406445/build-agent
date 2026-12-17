import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { router } from './router'
import './index.css'

// 在 React 渲染前同步设置主题类，避免闪烁
;(function () {
  try {
    const t = localStorage.getItem('theme')
    if (t === 'light') document.documentElement.classList.add('light')
  } catch {}
})()

const rootElement = document.getElementById('root')

if (!rootElement) {
  throw new Error('找不到 #root 挂载点')
}

createRoot(rootElement).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
