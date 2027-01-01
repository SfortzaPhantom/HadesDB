import {createElement, Moon, Sun} from 'lucide'

const storageKey = 'hades.theme'

export function initTheme() {
  const root = document.documentElement
  const button = document.querySelector('#themeToggle')
  const color = document.querySelector('meta[name="theme-color"]')
  if (!button) return

  function apply(theme) {
    const dark = theme === 'dark'
    root.dataset.theme = dark ? 'dark' : 'light'
    button.setAttribute('aria-pressed', String(dark))
    button.title = dark ? 'Switch to light theme' : 'Switch to dark theme'
    button.replaceChildren(createElement(dark ? Sun : Moon, {
      width: 18, height: 18, 'stroke-width': 1.75, 'aria-hidden': 'true'
    }))
    if (color) color.content = dark ? '#192330' : '#dce5ee'
  }

  let saved
  try { saved = localStorage.getItem(storageKey) } catch {}
  apply(saved)
  button.addEventListener('click', () => {
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark'
    apply(next)
    try { localStorage.setItem(storageKey, next) } catch {}
  })
  window.addEventListener('storage', event => {
    if (event.key === storageKey || event.key === null) apply(event.newValue)
  })
}
