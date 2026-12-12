import { Navigate, Route, Routes } from "react-router-dom";

import LoginForm from "./components/auth/LoginForm";
import SignupForm from "./components/auth/SignupForm";

import DashboardPage from "./pages/DashboardPage";
import ForbiddenPage from "./pages/ForbiddenPage";

import ProtectedRoute from "./routes/ProtectedRoute";
import RoleBasedRoute from "./routes/RoleBasedRoute";

function App() {
  return (
    <Routes>
      {/* Public Routes */}

      <Route path="/login" element={<LoginForm />} />

      <Route path="/signup" element={<SignupForm />} />

      <Route path="/forbidden" element={<ForbiddenPage />} />

      {/* Authenticated Routes */}

      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        }
      />

      {/* Student Routes */}

      <Route
        path="/student"
        element={
          <RoleBasedRoute allowedRoles={["student"]}>
            <DashboardPage />
          </RoleBasedRoute>
        }
      />

      {/* Operator Routes */}

      <Route
        path="/operator"
        element={
          <RoleBasedRoute allowedRoles={["operator"]}>
            <DashboardPage />
          </RoleBasedRoute>
        }
      />

      {/* Admin Routes */}

      <Route
        path="/admin"
        element={
          <RoleBasedRoute allowedRoles={["admin"]}>
            <DashboardPage />
          </RoleBasedRoute>
        }
      />

      {/* Default Route */}

      <Route path="/" element={<Navigate to="/dashboard" replace />} />

      {/* Not Found */}

      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default App;
