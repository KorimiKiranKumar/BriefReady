import React from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { WebSocketProvider } from './context/WebSocketContext'
import AppLayout from './components/layout/AppLayout'
import ProtectedRoute from './components/layout/ProtectedRoute'

import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import ProfilePage from './pages/ProfilePage'
import DashboardPage from './pages/DashboardPage'
import FindFreelancersPage from './pages/FindFreelancersPage'
import ClientRequestsPage from './pages/ClientRequestsPage'
import FreelancerRequestsPage from './pages/FreelancerRequestsPage'
import ProjectsPage from './pages/ProjectsPage'
import ProjectDetailPage from './pages/ProjectDetailPage'
import BriefGeneratorPage from './pages/BriefGeneratorPage'
import BriefWorkspacePage from './pages/BriefWorkspacePage'
import ClarificationsPage from './pages/ClarificationsPage'
import DeliverablesPage from './pages/DeliverablesPage'
import AISuggestionsPage from './pages/AISuggestionsPage'
import ProposalsPage from './pages/ProposalsPage'
import ScopeImpactPage from './pages/ScopeImpactPage'
import BudgetEstimatorPage from './pages/BudgetEstimatorPage'
import RiskPredictionPage from './pages/RiskPredictionPage'
import ClientApprovalStatusPage from './pages/ClientApprovalStatusPage'
import ClientPortalPage from './pages/ClientPortalPage'
import ScopeComparisonPage from './pages/ScopeComparisonPage'
import ScopeVersionsPage from './pages/ScopeVersionsPage'
import AuditTrailPage from './pages/AuditTrailPage'
import NotificationsPage from './pages/NotificationsPage'
import MessagesPage from './pages/MessagesPage'
import IdeasPage from './pages/IdeasPage'
import HelpSupportPage from './pages/HelpSupportPage'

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
  return (
    <AuthProvider>
      <BrowserRouter>
        <WebSocketProvider>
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
        </WebSocketProvider>
      </BrowserRouter>
    </AuthProvider>
  )
}
