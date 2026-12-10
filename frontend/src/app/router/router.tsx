import { createBrowserRouter, Navigate } from 'react-router';

import { LandingPage } from '@/pages/landing';
import { NotFoundPage } from '@/pages/not-found';
import { routes } from '@/shared/config';

import { RequireAuth } from '../layouts/RequireAuth';
import { RootLayout } from '../layouts/RootLayout';

export const router = createBrowserRouter([
  {
    element: <RootLayout />,
    children: [
      { path: routes.home, element: <LandingPage /> },
      // Рабочие страницы грузятся лениво — лендинг остаётся лёгким
      {
        path: routes.login,
        lazy: async () => ({ Component: (await import('@/pages/auth')).LoginPage }),
      },
      {
        path: routes.register,
        lazy: async () => ({ Component: (await import('@/pages/auth')).RegisterPage }),
      },
      { path: routes.legacyUpload, element: <Navigate to={routes.projects} replace /> },
      {
        element: <RequireAuth />,
        children: [
          {
            path: routes.projects,
            lazy: async () => ({ Component: (await import('@/pages/projects')).ProjectsPage }),
          },
          {
            path: routes.settings,
            lazy: async () => ({ Component: (await import('@/pages/settings')).SettingsPage }),
          },
          {
            path: routes.projectPattern,
            lazy: async () => ({ Component: (await import('@/pages/project')).ProjectPage }),
          },
          {
            path: routes.videoPattern,
            lazy: async () => ({ Component: (await import('@/pages/video')).VideoPage }),
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]);
