import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  Bell,
  Briefcase,
  Calculator,
  CheckSquare,
  ChevronDown,
  ClipboardList,
  FileCheck2,
  FolderKanban,
  GitBranch,
  HelpCircle,
  Inbox,
  LayoutDashboard,
  Lightbulb,
  LogOut,
  Menu,
  MessageCircleQuestion,
  MessageSquare,
  RefreshCw,
  Search,
  Send,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  User,
  Users,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { useWebSocket } from '../../context/WebSocketContext'
import { messagesAPI, notificationsAPI, projectsAPI, proposalsAPI } from '../../services/api'
import { formatDateTime } from '../../utils/formatters'
import { getNotificationMeta } from '../../utils/notificationMeta'

export default function AppLayout() {
  const { user, logout } = useAuth()
  const ws = useWebSocket()
  const navigate = useNavigate()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [unreadMessagesCount, setUnreadMessagesCount] = useState(0)
  const [apiBanner, setApiBanner] = useState({ status: 'ready', detail: '' })

  // Global search state
  const [searchQuery, setSearchQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchData, setSearchData] = useState({ projects: [], proposals: [], loaded: false })
  const [searching, setSearching] = useState(false)

  const notifContainerRef = useRef(null)
  const profileContainerRef = useRef(null)
  const searchContainerRef = useRef(null)
  const lastNotifSyncRef = useRef(0)

  const isFreelancer = String(user?.role || '').trim().toLowerCase() === 'freelancer'

  const loadNotifications = useCallback(async (force = false) => {
    const now = Date.now()
    if (!force && now - lastNotifSyncRef.current < 2000) return
    lastNotifSyncRef.current = now

    const notifTask =
      typeof notificationsAPI?.list === 'function'
        ? notificationsAPI
            .list()
            .then((data) => {
              setNotifications(data.items || [])
              setUnreadCount(data.unread_count || 0)
            })
            .catch(() => {})
        : Promise.resolve()

    const inboxTask =
      typeof messagesAPI?.inbox === 'function'
        ? messagesAPI
            .inbox()
            .then((inbox) => {
              setUnreadMessagesCount(inbox?.total_unread_messages || 0)
            })
            .catch(() => {})
        : Promise.resolve()

    await Promise.all([notifTask, inboxTask])
  }, [])

  const ensureSearchIndex = useCallback(async () => {
    if (searchData.loaded || searching) return
    setSearching(true)
    try {
      const [projList, propList] = await Promise.all([
        typeof projectsAPI?.list === 'function'
          ? projectsAPI.list({ include_archived: true }).catch(() => [])
          : Promise.resolve([]),
        typeof proposalsAPI?.listAll === 'function'
          ? proposalsAPI.listAll().catch(() => [])
          : Promise.resolve([]),
      ])
      setSearchData({
        projects: Array.isArray(projList) ? projList : [],
        proposals: Array.isArray(propList) ? propList : [],
        loaded: true,
      })
    } finally {
      setSearching(false)
    }
  }, [searchData.loaded, searching])

  useEffect(() => {
    const onMsgsUpdated = () => loadNotifications()
    const onNotifsUpdated = () => loadNotifications()
    window.addEventListener('briefready:messages-updated', onMsgsUpdated)
    window.addEventListener('briefready:notifications-updated', onNotifsUpdated)
    return () => {
      window.removeEventListener('briefready:messages-updated', onMsgsUpdated)
      window.removeEventListener('briefready:notifications-updated', onNotifsUpdated)
    }
  }, [loadNotifications])

  const prevWsStatusRef = useRef(ws?.wsStatus || 'disconnected')

  useEffect(() => {
    loadNotifications()
  }, [loadNotifications])

  useEffect(() => {
    const prev = prevWsStatusRef.current
    const next = ws?.wsStatus || 'disconnected'
    prevWsStatusRef.current = next
    // Sync missed notifications only when recovering into 'connected', never on intermediate state changes
    if (next === 'connected' && prev === 'reconnecting') {
      loadNotifications()
    }
  }, [ws?.wsStatus, loadNotifications])

  useEffect(() => {
    if (!ws) return undefined
    return ws.subscribe(() => {
      loadNotifications()
      setSearchData((prev) => ({ ...prev, loaded: false }))
    })
  }, [ws, loadNotifications])

  useEffect(() => {
    const status = ws?.wsStatus
    if (status === 'connected' || status === 'connecting') return undefined
    const fallbackInterval = setInterval(() => {
      if (typeof document === 'undefined' || document.visibilityState === 'visible') {
        loadNotifications()
      }
    }, 60000)
    return () => clearInterval(fallbackInterval)
  }, [ws?.wsStatus, loadNotifications])

  useEffect(() => {
    const onApiStatus = (e) => {
      setApiBanner(e.detail || { status: 'ready', detail: '' })
    }
    window.addEventListener('briefready:api-status', onApiStatus)
    return () => window.removeEventListener('briefready:api-status', onApiStatus)
  }, [])

  // Close menus on Escape
  useEffect(() => {
    if (!notifOpen && !sidebarOpen && !profileMenuOpen && !searchOpen) return undefined
    const handleEsc = (e) => {
      if (e.key === 'Escape') {
        setNotifOpen(false)
        setSidebarOpen(false)
        setProfileMenuOpen(false)
        setSearchOpen(false)
      }
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [notifOpen, sidebarOpen, profileMenuOpen, searchOpen])

  // Close dropdowns on outside click
  useEffect(() => {
    if (!notifOpen && !profileMenuOpen && !searchOpen) return undefined
    const handleOutside = (e) => {
      if (notifOpen && notifContainerRef.current && !notifContainerRef.current.contains(e.target)) {
        setNotifOpen(false)
      }
      if (
        profileMenuOpen &&
        profileContainerRef.current &&
        !profileContainerRef.current.contains(e.target)
      ) {
        setProfileMenuOpen(false)
      }
      if (searchOpen && searchContainerRef.current && !searchContainerRef.current.contains(e.target)) {
        setSearchOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [notifOpen, profileMenuOpen, searchOpen])

  const handleMarkRead = async (n) => {
    const meta = getNotificationMeta(n)
    try {
      if (!n.is_read && typeof notificationsAPI?.markRead === 'function') {
        await notificationsAPI.markRead(n.id)
        await loadNotifications()
      }
    } catch {
      // Non-blocking error; still allow navigation
    }
    setNotifOpen(false)
    navigate(meta.targetLink)
  }

  const handleMarkAllRead = async () => {
    if (typeof notificationsAPI?.markAllRead !== 'function') return
    try {
      await notificationsAPI.markAllRead()
      await loadNotifications()
    } catch {
      // Ignore transient error
    }
  }

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return { projects: [], proposals: [] }
    const matchingProjects = searchData.projects
      .filter(
        (p) =>
          String(p.name || '').toLowerCase().includes(q) ||
          String(p.description || '').toLowerCase().includes(q) ||
          String(p.client_name || '').toLowerCase().includes(q) ||
          String(p.freelancer_name || '').toLowerCase().includes(q)
      )
      .slice(0, 4)
    const matchingProposals = searchData.proposals
      .filter(
        (pr) =>
          String(pr.title || '').toLowerCase().includes(q) ||
          String(pr.project_name || '').toLowerCase().includes(q) ||
          String(pr.description || '').toLowerCase().includes(q)
      )
      .slice(0, 4)
    return { projects: matchingProjects, proposals: matchingProposals }
  }, [searchQuery, searchData])

  const handleSearchSubmit = (e) => {
    e.preventDefault()
    const clean = searchQuery.trim()
    setSearchOpen(false)
    navigate(clean ? `/projects?q=${encodeURIComponent(clean)}` : '/projects')
  }

  const clientNavGroups = [
    {
      section: 'Workspace',
      items: [
        { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
        { to: '/projects', label: 'My Projects', icon: FolderKanban },
        { to: '/find-freelancers', label: 'Find Freelancers', icon: Users },
        { to: '/client/requests', label: 'My Project Requests', icon: Send },
        { to: '/client-portal', label: 'Feature Approvals', icon: ShieldCheck },
      ],
    },
    {
      section: 'Scope & Intelligence',
      items: [
        { to: '/scope-history', label: 'Scope Management', icon: GitBranch },
        { to: '/briefs', label: 'Project Briefs', icon: FileCheck2 },
        { to: '/clarifications', label: 'Clarifications', icon: MessageCircleQuestion },
        { to: '/budget-estimator', label: 'Budget Estimator', icon: Calculator },
        { to: '/risk-analysis', label: 'Risk Prediction', icon: ShieldAlert },
      ],
    },
    {
      section: 'Communication & Support',
      items: [
        { to: '/messages', label: 'Messages', icon: MessageSquare, badge: unreadMessagesCount },
        { to: '/ideas', label: 'Idea Suggestions', icon: Lightbulb },
        { to: '/notifications', label: 'Notifications', icon: Bell, badge: unreadCount },
        { to: '/settings', label: 'Settings', icon: Settings },
        { to: '/help', label: 'Help & Support', icon: HelpCircle },
      ],
    },
  ]

  const freelancerNavGroups = [
    {
      section: 'Workspace',
      items: [
        { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
        { to: '/projects', label: 'My Projects', icon: FolderKanban },
        { to: '/freelancer/requests', label: 'Incoming Requests', icon: Inbox },
        { to: '/proposals', label: 'Feature Proposals', icon: ClipboardList },
        { to: '/approval-status', label: 'Feature Approvals', icon: ShieldCheck },
      ],
    },
    {
      section: 'Scope & AI Tools',
      items: [
        { to: '/versions', label: 'Scope Management', icon: GitBranch },
        { to: '/brief-generator', label: 'AI Brief Generator', icon: Sparkles },
        { to: '/budget-estimator', label: 'Budget Estimator', icon: Calculator },
        { to: '/risk-analysis', label: 'Risk Prediction', icon: ShieldAlert },
        { to: '/workspace', label: 'Brief Workspace', icon: Briefcase },
        { to: '/clarifications', label: 'Clarifications', icon: MessageCircleQuestion },
        { to: '/deliverables', label: 'Deliverables', icon: CheckSquare },
        { to: '/suggestions', label: 'AI Suggestions', icon: Lightbulb },
        { to: '/impact-analyzer', label: 'Scope Impact Analyzer', icon: Activity },
      ],
    },
    {
      section: 'Communication & Support',
      items: [
        { to: '/messages', label: 'Messages', icon: MessageSquare, badge: unreadMessagesCount },
        { to: '/ideas', label: 'Idea Suggestions', icon: Lightbulb },
        { to: '/notifications', label: 'Notifications', icon: Bell, badge: unreadCount },
        { to: '/settings', label: 'Settings', icon: Settings },
        { to: '/help', label: 'Help & Support', icon: HelpCircle },
      ],
    },
  ]

  const navGroups = isFreelancer ? freelancerNavGroups : clientNavGroups

  const renderSidebarLinks = () => (
    <nav className="flex-1 space-y-5 px-3 py-4 overflow-y-auto" aria-label="Sidebar Navigation">
      {navGroups.map((group) => (
        <div key={group.section}>
          <div className="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-widest text-violet-300/75">
            {group.section}
          </div>
          <div className="space-y-1">
            {group.items.map((item) => {
              const Icon = item.icon
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center justify-between rounded-xl px-3.5 py-2 text-[13px] font-medium transition-all duration-150 ${
                      isActive
                        ? 'bg-gradient-to-r from-[#7c3aed] to-[#9333ea] text-white shadow-md shadow-purple-950/40'
                        : 'text-violet-100/80 hover:bg-white/10 hover:text-white'
                    }`
                  }
                >
                  <span className="flex items-center gap-2.5 truncate">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </span>
                  {item.badge > 0 && (
                    <span className="rounded-full bg-fuchsia-400 px-2 py-0.5 text-[10px] font-bold text-[#1f1047] shrink-0">
                      {item.badge}
                    </span>
                  )}
                </NavLink>
              )
            })}
          </div>
        </div>
      ))}
    </nav>
  )

  return (
    <div className="flex min-h-screen bg-[#f6f4ff]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-navy-900 focus:px-4 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      {/* Desktop Dark Purple Sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:fixed lg:inset-y-0 bg-gradient-to-b from-[#1f1047] via-[#281459] to-[#170b37] text-white border-r border-violet-900/50 shadow-elevated">
        <div className="flex h-16 items-center gap-3 px-5 border-b border-white/10 shrink-0">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#8b5cf6] to-[#c026d3] text-white font-bold shadow-md">
            BR
          </div>
          <div className="min-w-0">
            <div className="font-display text-base font-bold tracking-tight text-white">BriefReady</div>
            <div className="text-[10px] text-violet-300 font-medium truncate">
              Clarity to Scope Control
            </div>
          </div>
        </div>

        {renderSidebarLinks()}

        <div className="border-t border-white/10 p-3.5 shrink-0">
          <div className="rounded-xl bg-white/10 backdrop-blur-sm p-3 border border-white/10">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-white truncate">{user?.name}</span>
              <div className="flex items-center gap-1 shrink-0">
                {user?.is_demo && (
                  <span className="rounded-md bg-fuchsia-400/25 border border-fuchsia-300/30 px-1.5 py-0.5 text-[9px] font-bold uppercase text-fuchsia-100">
                    Demo
                  </span>
                )}
                <span className="rounded-md bg-violet-400/25 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-100">
                  {user?.role}
                </span>
              </div>
            </div>
            <p className="mt-0.5 text-[11px] text-violet-200/75 truncate">{user?.email}</p>
            <button
              type="button"
              onClick={() => {
                logout()
                navigate('/login')
              }}
              className="mt-2.5 flex w-full items-center justify-center gap-2 rounded-lg bg-[#170b37]/80 px-3 py-1.5 text-xs font-semibold text-violet-100 hover:bg-[#170b37] hover:text-white transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile Sidebar Drawer */}
      {sidebarOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
          className="fixed inset-0 z-50 flex lg:hidden"
        >
          <div
            className="fixed inset-0 bg-[#170a36]/70 backdrop-blur-sm"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-10 flex w-72 flex-col bg-gradient-to-b from-[#1f1047] via-[#281459] to-[#170b37] text-white shadow-2xl">
            <div className="flex h-16 items-center justify-between px-5 border-b border-white/10">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-[#8b5cf6] to-[#c026d3] font-bold text-sm">
                  BR
                </div>
                <div>
                  <span className="font-display font-bold block leading-none">BriefReady</span>
                  <span className="text-[10px] text-violet-300">Clarity to Scope Control</span>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setSidebarOpen(false)}
                className="rounded-lg p-1.5 text-violet-200 hover:bg-white/10 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderSidebarLinks()}
            <div className="border-t border-white/10 p-4">
              <button
                type="button"
                onClick={() => {
                  logout()
                  navigate('/login')
                }}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-white/10 px-3 py-2 text-xs font-semibold text-white hover:bg-white/15"
              >
                <LogOut className="h-4 w-4" />
                Logout
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex flex-1 flex-col lg:pl-64 min-w-0">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-violet-100 bg-white/95 px-4 sm:px-6 backdrop-blur-md">
          <div className="flex items-center gap-3 flex-1 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setSidebarOpen(true)}
              className="rounded-xl p-2 text-slate-600 hover:bg-violet-50 hover:text-violet-700 lg:hidden shrink-0"
            >
              <Menu className="h-5 w-5" />
            </button>

            {/* Top Search Bar (Projects & Proposals) */}
            <div className="relative flex-1 max-w-md" ref={searchContainerRef}>
              <form onSubmit={handleSearchSubmit}>
                <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-violet-400" />
                <input
                  type="search"
                  value={searchQuery}
                  onFocus={() => {
                    setSearchOpen(true)
                    ensureSearchIndex()
                  }}
                  onChange={(e) => {
                    setSearchQuery(e.target.value)
                    setSearchOpen(true)
                    ensureSearchIndex()
                  }}
                  placeholder="Search projects and proposals..."
                  aria-label="Search projects and proposals"
                  className="w-full rounded-xl border border-violet-100 bg-lavender-50 pl-9 pr-3.5 py-2 text-xs sm:text-sm text-slate-900 placeholder-slate-400 transition focus:border-violet-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-violet-500/20"
                />
              </form>

              {searchOpen && searchQuery.trim().length > 0 && (
                <div className="absolute left-0 right-0 mt-2 rounded-2xl border border-violet-100 bg-white shadow-elevated z-50 overflow-hidden">
                  {searching && !searchData.loaded ? (
                    <div className="px-4 py-4 text-xs text-slate-500">Searching...</div>
                  ) : searchResults.projects.length === 0 && searchResults.proposals.length === 0 ? (
                    <div className="px-4 py-4 text-xs text-slate-500">
                      No matching projects or proposals for &ldquo;{searchQuery}&rdquo;.
                    </div>
                  ) : (
                    <div className="max-h-80 overflow-y-auto divide-y divide-violet-50">
                      {searchResults.projects.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-violet-500">
                            Projects
                          </div>
                          {searchResults.projects.map((p) => (
                            <button
                              key={p.id}
                              type="button"
                              onClick={() => {
                                setSearchOpen(false)
                                navigate(`/projects/${p.id}`)
                              }}
                              className="w-full text-left flex items-center justify-between rounded-xl px-3 py-2 text-xs hover:bg-violet-50/70 transition"
                            >
                              <span className="font-semibold text-slate-900 truncate">{p.name}</span>
                              <span className="text-[11px] font-medium text-violet-600 shrink-0 ml-2">
                                View →
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                      {searchResults.proposals.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-violet-500">
                            Proposals
                          </div>
                          {searchResults.proposals.map((pr) => (
                            <button
                              key={pr.id}
                              type="button"
                              onClick={() => {
                                setSearchOpen(false)
                                navigate(
                                  isFreelancer
                                    ? `/projects/${pr.project_id}/proposals`
                                    : `/projects/${pr.project_id}/portal`
                                )
                              }}
                              className="w-full text-left flex items-center justify-between rounded-xl px-3 py-2 text-xs hover:bg-violet-50/70 transition"
                            >
                              <div className="min-w-0">
                                <div className="font-semibold text-slate-900 truncate">{pr.title}</div>
                                <div className="text-[10px] text-slate-500 truncate">{pr.project_name}</div>
                              </div>
                              <span className="text-[11px] font-medium text-violet-600 shrink-0 ml-2">
                                Open →
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {/* Real-Time WebSocket Sync Indicator */}
            <span
              title={
                ws?.wsStatus === 'connected'
                  ? 'Real-time WebSocket synchronization active'
                  : ws?.wsStatus === 'disconnected'
                  ? 'WebSocket disconnected (using automatic REST fallback)'
                  : 'Using automatic REST fallback while connecting'
              }
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold border ${
                ws?.wsStatus === 'connected'
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : ws?.wsStatus === 'disconnected'
                  ? 'bg-rose-50 text-rose-700 border-rose-200'
                  : 'bg-amber-50 text-amber-700 border-amber-200'
              }`}
            >
              {ws?.wsStatus === 'connected' ? (
                <>
                  <Wifi className="h-3 w-3" />
                  Live Sync
                </>
              ) : (
                <>
                  <WifiOff className="h-3 w-3" />
                  {ws?.wsStatus === 'reconnecting'
                    ? 'Reconnecting'
                    : ws?.wsStatus === 'disconnected'
                    ? 'Offline'
                    : 'Connecting...'}
                </>
              )}
            </span>

            <span
              className={`hidden md:inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold border ${
                isFreelancer
                  ? 'bg-violet-50 text-violet-700 border-violet-200'
                  : 'bg-fuchsia-50 text-purple-700 border-purple-200'
              }`}
            >
              {isFreelancer ? 'Freelancer Account' : 'Client Account'}
            </span>

            {/* Notification Bell */}
            <div className="relative" ref={notifContainerRef}>
              <button
                type="button"
                onClick={() => {
                  setProfileMenuOpen(false)
                  setNotifOpen((v) => !v)
                  loadNotifications()
                }}
                className="relative rounded-xl border border-violet-200/80 bg-white p-2 text-slate-600 hover:bg-violet-50 hover:text-violet-700 transition"
                aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : 'Notifications'}
                aria-expanded={notifOpen}
                aria-haspopup="true"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-gradient-to-r from-[#7c3aed] to-[#c026d3] px-1 text-[10px] font-bold text-white shadow-sm">
                    {unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl border border-violet-100 bg-white shadow-elevated z-50">
                  <div className="flex items-center justify-between border-b border-violet-50 px-4 py-3">
                    <span className="text-sm font-bold text-slate-900">Notifications</span>
                    {unreadCount > 0 && (
                      <button
                        type="button"
                        onClick={handleMarkAllRead}
                        className="text-xs font-semibold text-violet-600 hover:underline"
                      >
                        Mark all read
                      </button>
                    )}
                  </div>
                  <div className="max-h-96 overflow-y-auto divide-y divide-violet-50">
                    {notifications.length === 0 ? (
                      <div className="flex flex-col items-center justify-center px-4 py-8 text-center">
                        <div className="mb-2.5 flex h-10 w-10 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                          <Bell className="h-5 w-5" />
                        </div>
                        <p className="text-xs font-bold text-slate-900">No notifications yet</p>
                        <p className="mt-1 text-[11px] text-slate-500">
                          Alerts for unread messages, new proposals, approvals, and scope changes will appear here.
                        </p>
                      </div>
                    ) : (
                      notifications.slice(0, 8).map((n) => {
                        const meta = getNotificationMeta(n)
                        const CategoryIcon = meta.icon
                        return (
                          <button
                            key={n.id}
                            type="button"
                            onClick={() => handleMarkRead(n)}
                            className={`w-full text-left px-4 py-3 hover:bg-violet-50/40 transition-colors ${
                              !n.is_read
                                ? 'border-l-4 border-l-violet-600 bg-violet-50/45'
                                : 'opacity-85 hover:opacity-100'
                            }`}
                          >
                            <div className="flex items-start gap-2.5">
                              <div
                                className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${meta.iconClass}`}
                              >
                                <CategoryIcon className="h-3.5 w-3.5" />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span
                                    className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${meta.badgeClass}`}
                                  >
                                    {meta.label}
                                  </span>
                                  {!n.is_read ? (
                                    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-violet-700 shrink-0">
                                      <span className="h-1.5 w-1.5 rounded-full bg-violet-600" />
                                      Unread
                                    </span>
                                  ) : (
                                    <span className="text-[10px] font-medium text-slate-400 shrink-0">Read</span>
                                  )}
                                </div>
                                <p className="mt-1 text-xs font-semibold text-slate-900 line-clamp-1">{n.title}</p>
                                <p className="mt-0.5 text-xs text-slate-600 line-clamp-2">{n.message}</p>
                                <p className="mt-1 text-[10px] text-slate-400">{formatDateTime(n.created_at)}</p>
                              </div>
                            </div>
                          </button>
                        )
                      })
                    )}
                  </div>
                  <div className="border-t border-violet-50 px-4 py-2.5 text-center">
                    <Link
                      to="/notifications"
                      onClick={() => setNotifOpen(false)}
                      className="text-xs font-semibold text-violet-600 hover:underline"
                    >
                      View all notifications
                    </Link>
                  </div>
                </div>
              )}
            </div>

            {/* User Profile Avatar & Dropdown */}
            <div className="relative" ref={profileContainerRef}>
              <button
                type="button"
                onClick={() => {
                  setNotifOpen(false)
                  setProfileMenuOpen((v) => !v)
                }}
                aria-label="User profile menu"
                aria-expanded={profileMenuOpen}
                aria-haspopup="true"
                className="flex items-center gap-2 rounded-xl border border-violet-200/80 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-violet-50/70 transition"
              >
                <div className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-[#7c3aed] to-[#c026d3] text-[11px] font-bold text-white">
                  {user?.name?.charAt(0)?.toUpperCase() || 'U'}
                </div>
                <span className="hidden sm:inline max-w-[110px] truncate">{user?.name}</span>
                <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
              </button>

              {profileMenuOpen && (
                <div className="absolute right-0 mt-2 w-60 rounded-2xl border border-violet-100 bg-white shadow-elevated z-50 py-2">
                  <div className="px-4 py-2.5 border-b border-violet-50">
                    <div className="text-xs font-bold text-slate-900 truncate">{user?.name}</div>
                    <div className="text-[11px] text-slate-500 truncate">{user?.email}</div>
                    <span className="mt-1.5 inline-flex rounded-full bg-violet-50 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-700">
                      {user?.role}
                    </span>
                  </div>
                  <div className="py-1">
                    <Link
                      to="/profile"
                      onClick={() => setProfileMenuOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-violet-50 hover:text-violet-800"
                    >
                      <User className="h-3.5 w-3.5 text-violet-600" />
                      My Profile
                    </Link>
                    <Link
                      to="/settings"
                      onClick={() => setProfileMenuOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-violet-50 hover:text-violet-800"
                    >
                      <Settings className="h-3.5 w-3.5 text-violet-600" />
                      Settings
                    </Link>
                    <Link
                      to="/help"
                      onClick={() => setProfileMenuOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-violet-50 hover:text-violet-800"
                    >
                      <HelpCircle className="h-3.5 w-3.5 text-violet-600" />
                      Help &amp; Support
                    </Link>
                  </div>
                  <div className="border-t border-violet-50 pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        setProfileMenuOpen(false)
                        logout()
                        navigate('/login')
                      }}
                      className="flex w-full items-center gap-2.5 px-4 py-2 text-xs font-semibold text-rose-600 hover:bg-rose-50"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                      Sign out
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main id="main-content" className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {apiBanner.status === 'waking' && (
            <div className="mb-4 flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-800">
              <RefreshCw className="h-4 w-4 animate-spin text-amber-600 shrink-0" />
              <span>{apiBanner.detail}</span>
            </div>
          )}
          {apiBanner.status === 'offline' && (
            <div className="mb-4 flex items-center gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
              <AlertTriangle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{apiBanner.detail}</span>
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
