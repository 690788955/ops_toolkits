import React from 'react'

// 侧边菜单与页面里复用的一组线性图标。统一 24×24 viewBox、currentColor 填充，
// 这样颜色只由 CSS 决定，深色选中态不需要另备一套图。
const PATHS = {
  play: 'M8 5.5v13a1 1 0 0 0 1.52.85l10.4-6.5a1 1 0 0 0 0-1.7L9.52 4.65A1 1 0 0 0 8 5.5Z',
  flow: 'M5 4h5v4H5V4Zm9 12h5v4h-5v-4ZM7.5 8v5.5a3 3 0 0 0 3 3H11V14h3v2h-.5a5 5 0 0 1-5-5V8h2Z',
  history: 'M12 4a8 8 0 1 0 7.75 10h-2.06A6 6 0 1 1 12 6c1.66 0 3.14.67 4.22 1.76L13 11h7V4l-2.3 2.3A7.96 7.96 0 0 0 12 4Zm-1 4v4.4l3.3 2-1 1.65L10 13.6V8h1Z',
  settings: 'M9.4 16.6 4.8 12l4.6-4.6L8 6l-6 6 6 6 1.4-1.4Zm5.2 0 4.6-4.6-4.6-4.6L16 6l6 6-6 6-1.4-1.4Z',
  sliders: 'M3 5h11v2H3V5Zm15 0h3v2h-3V5ZM3 17h5v2H3v-2Zm9 0h9v2h-9v-2ZM10 3h2v6h-2V3Zm6 12h2v6h-2v-6Z',
  terminal: 'M4 4h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-6v2h3v2H7v-2h3v-2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm0 2v9h16V6H4Zm2.7 2.2 2.8 2.8-2.8 2.8 1.4 1.4L12.9 11 8.1 6.2l-1.4 1.4Z',
  env: 'M4 4h5v2H6v12h3v2H4V4Zm16 0v16h-5v-2h3V6h-3V4h5Z',
  search: 'M10 3a7 7 0 1 1-4.94 11.94l-3.3 3.3-1.42-1.42 3.3-3.3A7 7 0 0 1 10 3Zm0 2a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z',
  check: 'M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4L9 16.2Z',
  target: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16Zm0 3a5 5 0 1 0 0 10 5 5 0 0 0 0-10Zm0 2a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z',
  shield: 'M12 2 4 5v6.5c0 4.6 3.4 8.9 8 10.5 4.6-1.6 8-5.9 8-10.5V5l-8-3Zm0 2.2 6 2.25v5.05c0 3.6-2.5 6.9-6 8.3-3.5-1.4-6-4.7-6-8.3V6.45l6-2.25Z',
  help: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16Zm.1 2.5c-1.9 0-3.3 1.2-3.3 3h2c0-.7.5-1.2 1.3-1.2.7 0 1.2.4 1.2 1 0 .5-.2.8-.9 1.2-1 .6-1.5 1.2-1.5 2.4v.6h2v-.5c0-.6.3-.9 1-1.3 1-.6 1.5-1.3 1.5-2.4 0-1.7-1.4-2.8-3.3-2.8Zm-.1 9a1.2 1.2 0 1 0 0 2.4 1.2 1.2 0 0 0 0-2.4Z',
  chevron: 'M9 6.4 10.4 5l7 7-7 7L9 17.6l5.6-5.6L9 6.4Z'
}

export function NavIcon({name, size = 18, className = ''}) {
  const path = PATHS[name] || PATHS.play
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} className={className} aria-hidden="true" focusable="false">
      <path d={path} fill="currentColor" />
    </svg>
  )
}

export default NavIcon