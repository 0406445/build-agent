import { useState, useEffect } from 'react'

export type Theme = 'dark' | 'light'

function getStoredTheme(): Theme {
  try {
    const v = localStorage.getItem('theme')
    if (v === 'light' || v === 'dark') return v
  } catch {}
  return 'dark'
}

// ── 模块级单例 ───────────────────────────────────────────
// 保证所有调用 useTheme() 的组件共享同一个状态，
// toggle 一次所有订阅者同步更新，无需 Context Provider。
let currentTheme: Theme = getStoredTheme()
const listeners = new Set<(t: Theme) => void>()

function applyTheme(theme: Theme) {
  currentTheme = theme
  if (theme === 'light') {
    document.documentElement.classList.add('light')
  } else {
    document.documentElement.classList.remove('light')
  }
  try {
    localStorage.setItem('theme', theme)
  } catch {}
  listeners.forEach((fn) => fn(theme))
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(currentTheme)

  useEffect(() => {
    // 订阅主题变化
    const handler = (t: Theme) => setTheme(t)
    listeners.add(handler)
    return () => {
      listeners.delete(handler)
    }
  }, [])

  const toggle = () => applyTheme(currentTheme === 'dark' ? 'light' : 'dark')

  return { theme, toggle }
}
