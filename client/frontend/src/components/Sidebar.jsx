import { NavLink } from 'react-router-dom'

// 메뉴 그림: 24×24 선 그림(굵기와 색은 CSS가 정한다)
const ICONS = {
  live: <><circle cx="12" cy="12" r="3" /><path d="M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8" /></>,
  playback: <><rect x="3.5" y="5" width="17" height="14" /><path d="M10.2 9.2v5.6l4.6-2.8z" /></>,
  logs: <path d="M5 6.5h14M5 12h14M5 17.5h9" />,
  settings: <><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></>,
}

const NAV = [
  { to: '/live',     icon: 'live',     label: '실시간' },
  { to: '/playback', icon: 'playback', label: '재생' },
  { to: '/logs',     icon: 'logs',     label: '로그' },
  { to: '/settings', icon: 'settings', label: '설정' },
]

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <span className="brand-text">SCENELOG</span>
        <span className="brand-icon">CCTV · 구조화 로그</span>
      </div>
      <nav className="sidebar-nav">
        {NAV.map(({ to, icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `nav-item ${isActive ? 'active' : ''}`
            }
          >
            <span className="nav-icon"><svg viewBox="0 0 24 24">{ICONS[icon]}</svg></span>
            <span className="nav-label">{label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-footer">
        <span className="rec-dot" />
        <span>자동 녹화 중</span>
      </div>
    </aside>
  )
}
