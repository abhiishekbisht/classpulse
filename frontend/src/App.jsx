import { BrowserRouter, Navigate, Route, Routes, Link } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import { StudioPage } from "./pages/StudioPage";
import { ClassroomsPage } from "./pages/ClassroomsPage";
import { TimetablePage } from "./pages/TimetablePage";
import { ReportsPage } from "./pages/ReportsPage";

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

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/studio" replace />} />
        <Route element={<AppLayout />}>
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

          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
