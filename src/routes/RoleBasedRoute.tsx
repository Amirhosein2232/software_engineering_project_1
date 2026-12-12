import { type ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import type { UserRole } from "../auth/auth.types";
import ProtectedRoute from "./ProtectedRoute";

interface RoleBasedRouteProps {
  children: ReactNode;
  allowedRoles: UserRole[];
}

// Check user role after authentication
const RoleCheck = ({ children, allowedRoles }: RoleBasedRouteProps) => {
  const { user } = useAuth();

  // User must be authenticated
  if (!user) {
    return <Navigate to="/login" replace />;
  }

  // Check authorization
  if (!allowedRoles.includes(user.role_name)) {
    return <Navigate to="/forbidden" replace />;
  }

  return <>{children}</>;
};

// Authentication + Authorization
const RoleBasedRoute = ({ children, allowedRoles }: RoleBasedRouteProps) => {
  return (
    <ProtectedRoute>
      <RoleCheck allowedRoles={allowedRoles}>{children}</RoleCheck>
    </ProtectedRoute>
  );
};

export default RoleBasedRoute;
