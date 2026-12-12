import { healthAPI } from './services/api'
import React, { Suspense, lazy, useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { WebSocketProvider } from './context/WebSocketContext'
import AppLayout from './components/layout/AppLayout'
import ProtectedRoute from './components/layout/ProtectedRoute'

import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import DashboardPage from './pages/DashboardPage'

const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const FindFreelancersPage = lazy(() => import('./pages/FindFreelancersPage'))
const ClientRequestsPage = lazy(() => import('./pages/ClientRequestsPage'))
const FreelancerRequestsPage = lazy(() => import('./pages/FreelancerRequestsPage'))
const ProjectsPage = lazy(() => import('./pages/ProjectsPage'))
const ProjectDetailPage = lazy(() => import('./pages/ProjectDetailPage'))
const BriefGeneratorPage = lazy(() => import('./pages/BriefGeneratorPage'))
const BriefWorkspacePage = lazy(() => import('./pages/BriefWorkspacePage'))
const ClarificationsPage = lazy(() => import('./pages/ClarificationsPage'))
const DeliverablesPage = lazy(() => import('./pages/DeliverablesPage'))
const AISuggestionsPage = lazy(() => import('./pages/AISuggestionsPage'))
const ProposalsPage = lazy(() => import('./pages/ProposalsPage'))
const ScopeImpactPage = lazy(() => import('./pages/ScopeImpactPage'))
const BudgetEstimatorPage = lazy(() => import('./pages/BudgetEstimatorPage'))
const RiskPredictionPage = lazy(() => import('./pages/RiskPredictionPage'))
const ClientApprovalStatusPage = lazy(() => import('./pages/ClientApprovalStatusPage'))
const ClientPortalPage = lazy(() => import('./pages/ClientPortalPage'))
const ScopeComparisonPage = lazy(() => import('./pages/ScopeComparisonPage'))
const ScopeVersionsPage = lazy(() => import('./pages/ScopeVersionsPage'))
const AuditTrailPage = lazy(() => import('./pages/AuditTrailPage'))
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'))
const MessagesPage = lazy(() => import('./pages/MessagesPage'))
const IdeasPage = lazy(() => import('./pages/IdeasPage'))
const HelpSupportPage = lazy(() => import('./pages/HelpSupportPage'))

function PageLoader() {
  return (
    <div className="flex min-h-[50vh] items-center justify-center">
      <div
        role="status"
        aria-label="Loading page"
        className="h-9 w-9 animate-spin rounded-full border-4 border-violet-600 border-t-transparent"
      />
    </div>
  )
}

function LandingEntry() {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f6f4ff]">
        <div className="h-9 w-9 animate-spin rounded-full border-4 border-violet-600 border-t-transparent" />
      </div>
    )
  }
  return user ? <Navigate to="/dashboard" replace /> : <LandingPage />
}

export default function App() {
    useEffect(() => {
    healthAPI.warmUp()
  }, [])
  return (
    <AuthProvider>
      <BrowserRouter>
        <WebSocketProvider>
          <Suspense fallback={<PageLoader />}>
            <Routes>
          <Route path="/" element={<LandingEntry />} />
          <Route path="/welcome" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          <Route
            element={
              <ProtectedRoute>
                <AppLayout />
              </ProtectedRoute>
            }
          >
            <Route path="dashboard" element={<DashboardPage />} />

            {/* Client Discovery & Requests */}
            <Route
              path="find-freelancers"
              element={
                <ProtectedRoute allowedRoles={['client']}>
                  <FindFreelancersPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="client/requests"
              element={
                <ProtectedRoute allowedRoles={['client']}>
                  <ClientRequestsPage />
                </ProtectedRoute>
              }
            />

            {/* Freelancer Incoming Requests */}
            <Route
              path="freelancer/requests"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <FreelancerRequestsPage />
                </ProtectedRoute>
              }
            />

            {/* Assigned Projects */}
            <Route path="projects" element={<ProjectsPage />} />
            <Route path="projects/:id" element={<ProjectDetailPage />} />

            {/* AI Brief Generator & Workspace */}
            <Route
              path="brief-generator"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <BriefGeneratorPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="projects/:id/brief-generator"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <BriefGeneratorPage />
                </ProtectedRoute>
              }
            />
            <Route path="workspace" element={<BriefWorkspacePage />} />
            <Route path="briefs" element={<BriefWorkspacePage />} />
            <Route path="projects/:id/brief" element={<BriefWorkspacePage />} />

            {/* Clarification Q&A */}
            <Route path="clarifications" element={<ClarificationsPage />} />
            <Route path="projects/:id/clarifications" element={<ClarificationsPage />} />

            {/* Deliverables Checklist */}
            <Route
              path="deliverables"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <DeliverablesPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="projects/:id/deliverables"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <DeliverablesPage />
                </ProtectedRoute>
              }
            />

            {/* AI Suggestions */}
            <Route
              path="suggestions"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <AISuggestionsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="projects/:id/suggestions"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <AISuggestionsPage />
                </ProtectedRoute>
              }
            />

            {/* Feature Proposals, Impact Analyzer & Client Approval Status */}
            <Route
              path="proposals"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <ProposalsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="projects/:id/proposals"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <ProposalsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="impact-analyzer"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <ScopeImpactPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="approval-status"
              element={
                <ProtectedRoute allowedRoles={['freelancer']}>
                  <ClientApprovalStatusPage />
                </ProtectedRoute>
              }
            />

            {/* Budget & Effort Feasibility Estimator */}
            <Route path="budget-estimator" element={<BudgetEstimatorPage />} />
            <Route path="projects/:id/estimator" element={<BudgetEstimatorPage />} />

            {/* AI Project Failure Prediction & Risk Engine */}
            <Route path="risk-analysis" element={<RiskPredictionPage />} />
            <Route path="projects/:id/risks" element={<RiskPredictionPage />} />

            {/* Client Feature Approval Portal */}
            <Route path="client-portal" element={<ClientPortalPage />} />
            <Route path="projects/:id/portal" element={<ClientPortalPage />} />
            <Route path="projects/:id/client-portal" element={<ClientPortalPage />} />

            {/* Scope Comparison, Versions & Audit Trail */}
            <Route path="projects/:id/comparison" element={<ScopeComparisonPage />} />
            <Route path="versions" element={<ScopeVersionsPage />} />
            <Route path="scope-history" element={<ScopeVersionsPage />} />
            <Route path="projects/:id/versions" element={<ScopeVersionsPage />} />

            <Route path="audit-trail" element={<AuditTrailPage />} />
            <Route path="projects/:id/audit" element={<AuditTrailPage />} />

            {/* Two-Way Messaging & Idea Suggestions */}
            <Route path="messages" element={<MessagesPage />} />
            <Route path="projects/:id/messages" element={<MessagesPage />} />
            <Route path="ideas" element={<IdeasPage />} />
            <Route path="projects/:id/ideas" element={<IdeasPage />} />

            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="settings" element={<ProfilePage />} />
            <Route path="help" element={<HelpSupportPage />} />
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Routes>
          </Suspense>
        </WebSocketProvider>
      </BrowserRouter>
    </AuthProvider>
  )
}
