import React, { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider, CssBaseline } from '@mui/material';
import { AuthProvider, useAuth, ROLES } from './context/AuthContext';
import { BranchProvider } from './context/BranchContext';
import { getAppTheme } from './theme/theme';
import { MainLayout } from './components/layout/MainLayout';
import { Login } from './pages/Login';
import { PublicEnquiry } from './pages/PublicEnquiry';
import { LandingPage } from './pages/LandingPage';
import { BranchManagementPage } from './pages/BranchManagementPage';
import { LeadManagementPage } from './pages/LeadManagementPage';
import { CoursesPage } from './pages/CoursesPage';
import { UserManagementPage } from './pages/UserManagementPage';
import { FinancePage } from './pages/FinancePage';
import { ReportsPage } from './pages/ReportsPage';
import { StudentsPage } from './pages/StudentsPage';
import { TeachersPage } from './pages/TeachersPage';
import { TimetablePage } from './pages/TimetablePage';
import { CreateCoursePage } from './pages/CreateCoursePage';
import { CreateBatchPage } from './pages/CreateBatchPage';
import { AttendancePage } from './pages/AttendancePage';
import { AssignmentsPage } from './pages/AssignmentsPage';
import { MaterialsPage } from './pages/MaterialsPage';
import { ExamsPage } from './pages/ExamsPage';
import { BatchProgressPage } from './pages/BatchProgressPage';
import { PipelineStagePage } from './pages/pipeline/PipelineStagePage';
import { FollowUpsPage } from './pages/FollowUpsPage';
import { LeadConversionPage } from './pages/LeadConversionPage';
import { ProfilePage } from './pages/ProfilePage';
import { ChangePasswordPage } from './pages/ChangePasswordPage';
import { KnowledgeBasePage } from './pages/KnowledgeBasePage';
import { CourseSyllabiPage } from './pages/CourseSyllabiPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { RagAssistantWidget } from './components/rag/RagAssistantWidget';

// Dashboards
import { SuperAdminDashboard } from './pages/dashboards/SuperAdminDashboard';
import { BranchAdminDashboard } from './pages/dashboards/BranchAdminDashboard';
import { TeacherDashboard } from './pages/dashboards/TeacherDashboard';
import { StudentDashboard } from './pages/dashboards/StudentDashboard';
import { ParentDashboard } from './pages/dashboards/ParentDashboard';
import { AccountantDashboard } from './pages/dashboards/AccountantDashboard';
import { ReceptionistDashboard } from './pages/dashboards/ReceptionistDashboard';
import { HRDashboard } from './pages/dashboards/HRDashboard';
import { PlacementsPage } from './pages/placements/PlacementsPage';
import { PlacementAlertsPage } from './pages/placements/PlacementAlertsPage';

export const DashboardRouter = () => {
  const { activeRole } = useAuth();

  switch (activeRole) {
    case ROLES.SUPER_ADMIN:
      return <SuperAdminDashboard />;
    case ROLES.BRANCH_ADMIN:
      return <BranchAdminDashboard />;
    case ROLES.ADMISSION_COUNSELOR:
      return <ReceptionistDashboard />;
    case ROLES.TEACHER:
      return <TeacherDashboard />;
    case ROLES.STUDENT:
      return <StudentDashboard />;
    case ROLES.PARENT:
      return <ParentDashboard />;
    case ROLES.ACCOUNTANT:
      return <AccountantDashboard />;
    case ROLES.RECEPTIONIST:
      return <ReceptionistDashboard />;
    case ROLES.HR:
      return <HRDashboard />;
    default:
      return <SuperAdminDashboard />;
  }
};

export const RequireRole = ({ children, allowed }) => {
  const { activeRole } = useAuth();
  if (!allowed.includes(activeRole)) {
    return <Navigate to="/" replace />;
  }
  return children;
};

const AppContent = () => {
  const { isAuthenticated, user, themeMode } = useAuth();
  const theme = getAppTheme(themeMode);
  const [authViewMode, setAuthViewMode] = useState('landing'); // 'landing' | 'login' | 'enquiry'

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {!isAuthenticated ? (
        authViewMode === 'enquiry' ? (
          <PublicEnquiry onBackToLogin={() => setAuthViewMode('landing')} />
        ) : authViewMode === 'login' ? (
          <Login onOpenEnquiry={() => setAuthViewMode('enquiry')} onBackToLanding={() => setAuthViewMode('landing')} />
        ) : (
          <LandingPage onOpenLogin={() => setAuthViewMode('login')} onOpenEnquiry={() => setAuthViewMode('enquiry')} />
        )
      ) : user?.must_change_password ? (
        // First-login requirement: replace the temporary password before anything else.
        <ChangePasswordPage forceFirstLogin />
      ) : (
        <MainLayout>
          <Routes>
            <Route path="/" element={<DashboardRouter />} />
            <Route path="/branches" element={<BranchManagementPage />} />
            <Route path="/leads" element={<LeadManagementPage />} />
            <Route path="/courses" element={<CoursesPage />} />
            <Route path="/users" element={<UserManagementPage />} />
            <Route path="/finance" element={<FinancePage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route
              path="/students"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR, ROLES.HR]}>
                  <StudentsPage />
                </RequireRole>
              }
            />
            <Route path="/teachers" element={<TeachersPage />} />
            <Route path="/timetable" element={<TimetablePage />} />
            <Route
              path="/create-course"
              element={
                <RequireRole allowed={[ROLES.BRANCH_ADMIN]}>
                  <CreateCoursePage />
                </RequireRole>
              }
            />
            <Route
              path="/create-batch"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST]}>
                  <CreateBatchPage />
                </RequireRole>
              }
            />
            <Route
              path="/placements"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.HR, ROLES.STUDENT]}>
                  <PlacementsPage />
                </RequireRole>
              }
            />
            <Route
              path="/placement-alerts"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.HR]}>
                  <PlacementAlertsPage />
                </RequireRole>
              }
            />
            <Route
              path="/placement-students"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.HR]}>
                  <StudentsPage />
                </RequireRole>
              }
            />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/attendance" element={<AttendancePage />} />
            <Route
              path="/batches"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN]}>
                  <BatchProgressPage />
                </RequireRole>
              }
            />
            <Route
              path="/assignments"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.TEACHER, ROLES.STUDENT]}>
                  <AssignmentsPage />
                </RequireRole>
              }
            />
            <Route
              path="/exams"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.TEACHER, ROLES.STUDENT]}>
                  <ExamsPage />
                </RequireRole>
              }
            />
            <Route path="/materials" element={<MaterialsPage />} />
            <Route
              path="/pipeline/:stage"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR]}>
                  <PipelineStagePage />
                </RequireRole>
              }
            />
            <Route
              path="/followups"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR]}>
                  <FollowUpsPage />
                </RequireRole>
              }
            />
            <Route
              path="/convert"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR]}>
                  <LeadConversionPage />
                </RequireRole>
              }
            />
            <Route path="/profile" element={<ProfilePage />} />
            <Route
              path="/knowledge-base"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR]}>
                  <KnowledgeBasePage />
                </RequireRole>
              }
            />
            <Route
              path="/course-syllabi"
              element={
                <RequireRole allowed={[ROLES.SUPER_ADMIN, ROLES.BRANCH_ADMIN, ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR]}>
                  <CourseSyllabiPage />
                </RequireRole>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </MainLayout>
      )}
      <RagAssistantWidget onOpenEnquiry={() => setAuthViewMode('enquiry')} />
    </ThemeProvider>
  );
};

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <BranchProvider>
          <AppContent />
        </BranchProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

