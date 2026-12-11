import { Navigate, Outlet } from 'react-router-dom';
import type { UserMe } from '../lib/types';
import { useApi } from '../lib/useApi';
import { ErrorView, Loading } from '../ui/StateViews';

/** SDD 4.1.1 checkOnboarding(): unfinished onboarding -> /onboarding. */
export function OnboardingGate() {
  const { data, error, loading, reload } = useApi<UserMe>('/users/me');
  if (loading) return <Loading />;
  if (error) return <ErrorView error={error} onRetry={reload} />;
  if (data && !data.onboardingDone) return <Navigate to="/onboarding" replace />;
  return <Outlet />;
}
