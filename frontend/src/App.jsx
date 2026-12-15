import { BrowserRouter, Navigate, Route, Routes, Link, useLocation } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import { StudioPage } from "./pages/StudioPage";
import { ClassroomsPage } from "./pages/ClassroomsPage";
import { TimetablePage } from "./pages/TimetablePage";
import { ReportsPage } from "./pages/ReportsPage";
import { LoginPage } from "./pages/LoginPage";
import { AdminUsersPage } from "./pages/AdminUsersPage";
import { AuthProvider, useAuth } from "./hooks/useAuth";
import { FeedbackProvider } from "./components/FeedbackProvider";

function NotFoundPage() {
  return (
    <div className="panel" style={{ padding: 32, textAlign: "center" }}>
      <h1 style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>Page not found</h1>
      <p style={{ color: "var(--text-secondary)", marginBottom: 16 }}>
        The requested ClassPulse route does not exist.
      </p>
      <Link to="/studio" className="btn btn-primary">
        Return to Studio
      </Link>
    </div>
  );
}

function RequireAuth({ children }) {
  const { loading, fullyAuthenticated } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="login-shell">
        <div className="login-card" style={{ textAlign: "center", color: "var(--muted)" }}>
          Verifying administrator session…
        </div>
      </div>
    );
  }

  if (!fullyAuthenticated) {
    const next = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/login?next=${next}`} replace />;
  }

  return children;
}

export default function App() {
  return (
    <FeedbackProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/" element={<Navigate to="/studio" replace />} />
            <Route
              element={
                <RequireAuth>
                  <AppLayout />
                </RequireAuth>
              }
            >
              <Route path="/studio" element={<StudioPage />} />
              <Route path="/studio/upload" element={<StudioPage />} />
              <Route path="/studio/live-feed" element={<StudioPage />} />
              <Route path="/studio/webcam" element={<StudioPage />} />

              <Route path="/classrooms" element={<ClassroomsPage />} />
              <Route path="/classrooms/:id" element={<ClassroomsPage />} />

              <Route path="/timetable" element={<TimetablePage />} />
              <Route path="/timetable/:classroomId" element={<TimetablePage />} />

              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/reports/history" element={<ReportsPage />} />
              <Route path="/reports/:id" element={<ReportsPage />} />
              <Route path="/lectures/:id" element={<ReportsPage />} />

              <Route path="/admin/users" element={<AdminUsersPage />} />

              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </FeedbackProvider>
  );
}
