// OWNER: P6. Route guard: unauthenticated visitors go to /login. Uses GET /users/me (server-side session check).
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useApi } from '../../lib/useApi';
import { ErrorView, Loading } from '../../ui/StateViews';
import { toAuthMode } from './session';

interface Health {
  authentication: string;
}

export function RequireAuth() {
  const location = useLocation();
  const health = useApi<Health>('/health');
  const mode = toAuthMode(health.data?.authentication);
  const me = useApi<{ userId: string }>(health.data && mode === 'session' ? '/users/me' : null);

  if (health.loading) return <Loading />;
  if (health.error) return <ErrorView error={health.error} onRetry={health.reload} />;
  if (mode === 'dev-header') return <Outlet />; // local demo only: the server accepts X-Dev-User
  if (me.loading) return <Loading />;
  if (me.error?.status === 401)
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (me.error) return <ErrorView error={me.error} onRetry={me.reload} />;
  return <Outlet />;
}
