import React from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import DashboardPage from '../pages/DashboardPage'
import NotificationsPage from '../pages/NotificationsPage'
import AppLayout from '../components/layout/AppLayout'
import * as AuthContextModule from '../context/AuthContext'
import {
  dashboardAPI,
  estimationsAPI,
  messagesAPI,
  notificationsAPI,
  projectsAPI,
  proposalsAPI,
  risksAPI,
} from '../services/api'

vi.mock('../context/WebSocketContext', () => ({
  useWebSocket: () => ({ wsStatus: 'connected', subscribe: () => () => {} }),
}))

vi.mock('../hooks/useAutoRefreshOnFocus', () => ({
  useAutoRefreshOnFocus: vi.fn(),
}))

vi.mock('../hooks/useRealtimeSync', () => ({
  useRealtimeSync: vi.fn(),
}))

vi.mock('../services/api', () => ({
  dashboardAPI: {
    getStats: vi.fn(),
  },
  notificationsAPI: {
    list: vi.fn(),
    markRead: vi.fn(),
    markAllRead: vi.fn(),
  },
  messagesAPI: {
    inbox: vi.fn(),
  },
  projectsAPI: {
    list: vi.fn(),
  },
  proposalsAPI: {
    listAll: vi.fn(),
  },
  risksAPI: {
    latest: vi.fn(),
  },
  estimationsAPI: {
    latest: vi.fn(),
  },
}))

const CLIENT_USER = { id: 'cl-1', name: 'Rohan Client', email: 'rohan@client.com', role: 'client' }
const FREELANCER_USER = { id: 'fl-1', name: 'Maya Dev', email: 'maya@dev.com', role: 'freelancer' }

describe('Dashboard UI/UX Clarity, Empty States & Notifications', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows loading indicator while fetching and does NOT render empty states prematurely', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: CLIENT_USER })
    dashboardAPI.getStats.mockReturnValue(new Promise(() => {}))

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    )

    expect(screen.getByRole('status', { name: /loading dashboard/i })).toBeInTheDocument()
    expect(screen.queryByText(/no projects yet/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/no notifications yet/i)).not.toBeInTheDocument()
  })

  it('displays error state with Retry action when dashboard API fails, then recovers on retry', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: CLIENT_USER })
    dashboardAPI.getStats
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValueOnce({
        kpis: {
          active_projects: 0,
          pending_requests: 0,
          pending_approvals: 0,
          unread_notifications: 0,
          unread_messages: 0,
          pending_ideas: 0,
        },
        charts: { project_status: [], proposal_status: [] },
        recent_requests: [],
        recent_projects: [],
        recent_activities: [],
        recent_notifications: [],
        recent_messages: [],
        recent_ideas: [],
      })

    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    )

    expect(await screen.findByText(/unable to load dashboard/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /try again/i }))

    expect(await screen.findByText(/client dashboard — rohan/i)).toBeInTheDocument()
    expect(screen.getByText('No AI project insights yet')).toBeInTheDocument()
    expect(screen.getByText('No projects yet')).toBeInTheDocument()
    const createProjectCtas = screen.getAllByRole('link', { name: /create your first project/i })
    expect(createProjectCtas.length).toBeGreaterThanOrEqual(1)
    expect(createProjectCtas[0]).toHaveAttribute('href', '/find-freelancers')
    expect(screen.getByText('No notifications yet')).toBeInTheDocument()
    expect(screen.getByText('No messages yet')).toBeInTheDocument()
  })

  it('organizes Active Projects, Pending Actions, and Notifications for Freelancer with clear CTAs & badges', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: FREELANCER_USER })
    dashboardAPI.getStats.mockResolvedValue({
      kpis: {
        pending_requests: 2,
        total_projects: 1,
        active_projects: 1,
        pending_clarifications: 1,
        pending_approvals: 1,
        approved_proposals: 3,
        unread_notifications: 1,
        unread_messages: 2,
        pending_ideas: 1,
      },
      charts: {
        project_status: [{ name: 'In Development', count: 1 }],
        proposal_status: [{ name: 'Approved', count: 3 }],
      },
      recent_requests: [],
      recent_projects: [
        {
          id: 'proj-1',
          name: 'E-Commerce Platform',
          status: 'active',
          client_name: 'Rohan Client',
          freelancer_name: 'Maya Dev',
          budget: 50000,
          original_budget: 50000,
          currency: '₹',
          deadline: '2026-12-30',
          deliverables_total: 4,
          deliverables_completed: 2,
          pending_proposals_count: 1,
          current_version: 2,
        },
      ],
      recent_activities: [
        {
          id: 'act-1',
          project_id: 'proj-1',
          project_name: 'E-Commerce Platform',
          actor_name: 'Rohan Client',
          action: 'proposal_submitted',
          summary: 'Submitted Payment Gateway proposal for review',
          created_at: '2026-12-11T05:30:00Z',
        },
      ],
      recent_notifications: [
        {
          id: 'notif-1',
          type: 'new_proposal',
          title: 'Proposal Decision Ready',
          message: 'Client requested review on Payment Gateway proposal.',
          link: '/projects/proj-1/proposals',
          is_read: false,
          created_at: '2026-12-11T06:00:00Z',
        },
      ],
      recent_messages: [],
      recent_ideas: [],
    })
    risksAPI.latest.mockResolvedValue({
      overall_score: 72,
      risk_level: 'High Risk',
      summary: 'Budget shortfall and tight milestone schedule detected.',
      recommendations: [{ action: 'Increase project budget before Phase 2' }],
    })
    estimationsAPI.latest.mockResolvedValue({
      overall_complexity: 'High',
      total_estimated_hours: 120,
      estimated_cost_min: 70000,
      estimated_cost_max: 90000,
      budget_variance_status: 'UNDER-SCOPED',
      missing_requirements: [{ requirement: 'Shipping carrier integration details' }],
    })
    notificationsAPI.markRead.mockResolvedValue({ message: 'Notification marked as read.' })

    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/projects/:id/proposals" element={<div>Project Proposals Destination</div>} />
        </Routes>
      </MemoryRouter>
    )

    expect(await screen.findByText(/freelancer dashboard — maya/i)).toBeInTheDocument()
    // Command Center Bento Grid & Analytics
    expect(screen.getByText('Total Projects')).toBeInTheDocument()
    expect(screen.getByText('Upcoming Deadlines')).toBeInTheDocument()
    expect(screen.getByText('Unread Notifications')).toBeInTheDocument()
    expect(screen.getByText('Project Overview Analytics')).toBeInTheDocument()
    expect(screen.getByText('Budget Overview')).toBeInTheDocument()
    expect(screen.getByText('Completion Rate')).toBeInTheDocument()
    // Real AI Intelligence Panel insights from risksAPI & estimationsAPI
    expect(await screen.findByText('UNDER-SCOPED')).toBeInTheDocument()
    expect(screen.getByText('High Risk')).toBeInTheDocument()
    expect(screen.getByText('Overall Risk: 72/100')).toBeInTheDocument()
    expect(screen.getByText('Shipping carrier integration details')).toBeInTheDocument()
    expect(screen.getByText('Increase project budget before Phase 2')).toBeInTheDocument()
    // Live Activity Timeline
    expect(screen.getByText('Live Activity Timeline')).toBeInTheDocument()
    expect(screen.getByText('Submitted Payment Gateway proposal for review')).toBeInTheDocument()
    // Pending Actions section highlighted
    expect(screen.getByRole('heading', { name: /pending actions/i })).toBeInTheDocument()
    expect(screen.getByText(/incoming project requests/i)).toBeInTheDocument()
    expect(screen.getByText(/open clarification questions/i)).toBeInTheDocument()
    // Active Projects section with status badge, team members, progress, & View Details
    expect(screen.getAllByText('E-Commerce Platform').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('In Progress').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('Rohan Client').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Maya Dev')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /view details/i })).toHaveAttribute('href', '/projects/proj-1')
    expect(screen.getByText(/deliverables \(2\/4\)/i)).toBeInTheDocument()
    expect(screen.getByText('50%')).toBeInTheDocument()
    // Notifications card marks unread notification read & navigates
    expect(screen.getAllByText('New Proposal').length).toBeGreaterThanOrEqual(2)
    await user.click(screen.getByText('Proposal Decision Ready'))

    await waitFor(() => {
      expect(notificationsAPI.markRead).toHaveBeenCalledWith('notif-1')
    })
    expect(await screen.findByText('Project Proposals Destination')).toBeInTheDocument()
  })

  it('filters notifications, distinguishes read/unread, updates read status, and navigates on NotificationsPage', async () => {
    notificationsAPI.list.mockResolvedValue({
      unread_count: 1,
      items: [
        {
          id: 'n-unread',
          type: 'new_message',
          title: 'New Client Message',
          message: 'Rohan sent you feedback on deliverables.',
          link: '/projects/proj-1/messages',
          is_read: false,
          created_at: '2026-12-11T07:00:00Z',
        },
        {
          id: 'n-read',
          type: 'proposal_approved',
          title: 'Feature Approved',
          message: 'Dark Mode proposal was approved.',
          link: '/projects/proj-1/versions',
          is_read: true,
          created_at: '2026-12-10T10:00:00Z',
        },
      ],
    })
    notificationsAPI.markRead.mockResolvedValue({ message: 'Notification marked as read.' })

    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/notifications']}>
        <Routes>
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/projects/:id/messages" element={<div>Messages Thread Destination</div>} />
        </Routes>
      </MemoryRouter>
    )

    expect(await screen.findByText('New Client Message')).toBeInTheDocument()
    expect(screen.getByText('1 unread')).toBeInTheDocument()
    expect(screen.getAllByText('Unread').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('Read')).toBeInTheDocument()

    // Filter to Unread tab
    await user.click(screen.getByRole('tab', { name: /unread/i }))
    expect(screen.getByText('New Client Message')).toBeInTheDocument()
    expect(screen.queryByText('Feature Approved')).not.toBeInTheDocument()

    // Click unread notification -> marks read in backend and opens target page
    await user.click(screen.getByText('New Client Message'))
    await waitFor(() => {
      expect(notificationsAPI.markRead).toHaveBeenCalledWith('n-unread')
    })
    expect(await screen.findByText('Messages Thread Destination')).toBeInTheDocument()
  })

  it('supports Top Bar Search for projects & proposals and Profile Dropdown menu in AppLayout', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: CLIENT_USER,
      logout: vi.fn(),
    })
    notificationsAPI.list.mockResolvedValue({ items: [], unread_count: 3 })
    messagesAPI.inbox.mockResolvedValue({ total_unread_messages: 1, conversations: [] })
    projectsAPI.list.mockResolvedValue([
      { id: 'proj-9', name: 'Fintech Mobile Wallet', description: 'Wallet & KYC', client_name: 'Rohan', freelancer_name: 'Maya' },
    ])
    proposalsAPI.listAll.mockResolvedValue([
      { id: 'prop-9', project_id: 'proj-9', title: 'Biometric Login Upgrade', project_name: 'Fintech Mobile Wallet' },
    ])

    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/" element={<AppLayout />}>
            <Route path="dashboard" element={<div>Dashboard Body</div>} />
            <Route path="projects/:id" element={<div>Project Detail Body</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    )

    // Sidebar includes Settings & Help & Support plus Client nav links
    expect(screen.getByRole('link', { name: /^settings$/i })).toHaveAttribute('href', '/settings')
    expect(screen.getByRole('link', { name: /help & support/i })).toHaveAttribute('href', '/help')
    expect(await screen.findByRole('button', { name: /notifications \(3 unread\)/i })).toBeInTheDocument()

    // Profile dropdown opens My Profile, Settings & Help links
    await user.click(screen.getByRole('button', { name: /user profile menu/i }))
    expect(screen.getByRole('link', { name: /^my profile$/i })).toHaveAttribute('href', '/profile')
    expect(screen.getAllByText('rohan@client.com').length).toBeGreaterThanOrEqual(2)

    // Search projects & proposals displays matching project & proposal, and navigates on click
    const searchInput = screen.getByRole('searchbox', { name: /search projects and proposals/i })
    await user.type(searchInput, 'Fintech')
    expect(await screen.findByText('Biometric Login Upgrade')).toBeInTheDocument()
    const matches = await screen.findAllByText('Fintech Mobile Wallet')
    expect(matches.length).toBeGreaterThanOrEqual(1)
    await user.click(matches[0])
    expect(await screen.findByText('Project Detail Body')).toBeInTheDocument()
  })

  it('excludes client-waiting counts from Freelancer Pending Actions and routes directly to exact filtered queue', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: FREELANCER_USER })
    dashboardAPI.getStats.mockResolvedValue({
      kpis: {
        total_projects: 4,
        active_projects: 2,
        open_projects: 2,
        completed_projects: 1,
        pending_requests: 3,
        modification_requested: 0,
        revision_requested_scopes: 0,
        freelancer_clarifications: 0,
        pending_clarifications: 2,
        pending_approvals: 2,
        pending_ideas: 1,
        pending_ideas_for_me: 0,
        unread_messages: 0,
        unread_notifications: 0,
      },
      charts: { project_status: [], proposal_status: [] },
      recent_requests: [],
      recent_projects: [],
      recent_activities: [],
      recent_notifications: [],
      recent_messages: [],
      recent_ideas: [],
    })

    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/freelancer/requests" element={<div>Filtered Pending Requests View</div>} />
        </Routes>
      </MemoryRouter>
    )

    // Total must be 3 (real pending_requests only), NOT 7 or 8
    const pendingBtn = await screen.findByRole('button', { name: /pending actions/i })
    expect(pendingBtn).toHaveTextContent('3')
    expect(pendingBtn).toHaveTextContent(/across 1 queue/i)
    expect(screen.queryByText(/pending client approvals/i)).not.toBeInTheDocument()

    await user.click(pendingBtn)
    expect(await screen.findByText('Filtered Pending Requests View')).toBeInTheDocument()
  })

  it('separates Client pending items from action areas, excludes sent pending_requests, and links to exact projects', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: CLIENT_USER })
    dashboardAPI.getStats.mockResolvedValue({
      kpis: {
        total_projects: 4,
        active_projects: 3,
        open_projects: 3,
        completed_projects: 1,
        pending_initial_scope: 1,
        pending_approvals: 1,
        pending_clarifications: 2,
        pending_ideas_for_me: 1,
        unread_messages: 0,
        pending_requests: 2,
        unread_notifications: 3,
      },
      action_targets: {
        pending_initial_scope_project_id: 'demo-proj-ai-support',
        pending_approvals_project_id: 'demo-proj-ecommerce',
        pending_clarifications_project_id: 'demo-proj-ecommerce',
        pending_ideas_project_id: 'demo-proj-ecommerce',
      },
      charts: { project_status: [], proposal_status: [] },
      recent_requests: [],
      recent_projects: [],
      recent_activities: [],
      recent_notifications: [],
      recent_messages: [],
      recent_ideas: [],
    })

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
        </Routes>
      </MemoryRouter>
    )

    // Total must be 5 (1 initial + 1 approval + 2 clarifications + 1 idea), excluding pending_requests (2)
    const pendingBtn = await screen.findByRole('button', { name: /pending actions/i })
    expect(pendingBtn).toHaveTextContent('5')
    expect(pendingBtn).toHaveTextContent(/across 4 queues/i)
    expect(screen.getByText('5 pending items')).toBeInTheDocument()
    expect(screen.getByText('4 action areas pending')).toBeInTheDocument()
    expect(screen.queryByText(/pending project requests/i)).not.toBeInTheDocument()

    expect(screen.getByRole('link', { name: /review scope/i })).toHaveAttribute('href', '/projects/demo-proj-ai-support/brief')
    expect(screen.getByRole('link', { name: /review & approve/i })).toHaveAttribute('href', '/projects/demo-proj-ecommerce/portal')
    expect(screen.getByRole('link', { name: /answer questions/i })).toHaveAttribute('href', '/projects/demo-proj-ecommerce/clarifications')
    expect(screen.getByRole('link', { name: /review ideas/i })).toHaveAttribute('href', '/projects/demo-proj-ecommerce/ideas')
  })

  it('uses ?projectId= selector route when Client clarifications span multiple projects', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({ user: CLIENT_USER })
    dashboardAPI.getStats.mockResolvedValue({
      kpis: {
        total_projects: 4,
        active_projects: 3,
        completed_projects: 1,
        pending_initial_scope: 1,
        pending_approvals: 1,
        pending_clarifications: 2,
        pending_ideas_for_me: 1,
        unread_messages: 0,
        unread_notifications: 3,
      },
      action_targets: {
        pending_initial_scope_project_id: 'demo-proj-ai-support',
        pending_approvals_project_id: 'demo-proj-ecommerce',
        pending_clarifications_project_id: null,
        pending_clarifications_first_project_id: 'demo-proj-ecommerce',
        pending_ideas_project_id: 'demo-proj-ecommerce',
      },
      charts: { project_status: [], proposal_status: [] },
      recent_requests: [],
      recent_projects: [],
      recent_activities: [],
      recent_notifications: [],
      recent_messages: [],
      recent_ideas: [],
    })

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <DashboardPage />
      </MemoryRouter>
    )

    const clarHero = await screen.findByRole('link', { name: /clarifications \(2\)/i })
    expect(clarHero).toHaveAttribute('href', '/clarifications?projectId=demo-proj-ecommerce')
    expect(screen.getByRole('link', { name: /answer questions/i })).toHaveAttribute(
      'href',
      '/clarifications?projectId=demo-proj-ecommerce'
    )
  })
})
