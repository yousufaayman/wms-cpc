import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getToken, getTokenExpiry } from "@/lib/auth";
import { handleSessionExpired } from "@/lib/api/client";
import LoadingSpinner from "./LoadingSpinner";
import { useTranslation } from "@/hooks/useTranslation";

interface ProtectedRouteProps {
  children: React.ReactNode;
}

const ProtectedRoute = ({ children }: ProtectedRouteProps) => {
  const [isLoading, setIsLoading] = useState(true);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const navigate = useNavigate();
  const { t } = useTranslation();

  useEffect(() => {
    const token = getToken();
    if (!token) {
      navigate("/");
      return;
    }
    const expiresAt = getTokenExpiry(token);
    if (expiresAt !== null && expiresAt <= Date.now()) {
      handleSessionExpired();
      return;
    }
    setIsAuthenticated(true);
    setIsLoading(false);

    // Log out when the session ends while the page stays open.
    // (setTimeout can't take delays past ~24.8 days; tokens are far shorter.)
    if (expiresAt === null) return;
    const timer = window.setTimeout(handleSessionExpired, Math.min(expiresAt - Date.now(), 2 ** 31 - 1));
    return () => window.clearTimeout(timer);
  }, [navigate]);

  if (isLoading) {
    return <LoadingSpinner message={t("checkingAuthentication")} />;
  }

  if (!isAuthenticated) {
    return null;
  }

  return <>{children}</>;
};

export default ProtectedRoute;







