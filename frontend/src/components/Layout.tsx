import { NavLink, Outlet } from 'react-router-dom'

export function Layout() {
  return <div className="app-shell">
    <header className="topbar">
      <NavLink className="brand" to="/">AI <span>Insight</span></NavLink>
      <nav>
        <NavLink to="/" end>数据看板</NavLink>
        <NavLink to="/products">商品管理</NavLink>
        <NavLink to="/knowledge">企业知识库</NavLink>
        <NavLink to="/assistant">AI 数据助手</NavLink>
        <NavLink to="/import">数据导入</NavLink>
      </nav>
      <span className="phase-tag">V1.1 · 数据导入</span>
    </header>
    <main className="page-content"><Outlet /></main>
  </div>
}
