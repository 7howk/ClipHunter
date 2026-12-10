import type { ReactNode } from 'react';
import { Navigate, useSearchParams } from 'react-router';

import { useGetMeQuery } from '@/entities/user';
import { AuthForm } from '@/features/auth';
import { isSafeNext, routes } from '@/shared/config';
import { DemoApiNotice, PixelHeading } from '@/shared/ui';
import { SiteHeader } from '@/widgets/site-header';

import styles from './AuthPages.module.css';

interface AuthPageProps {
  mode: 'login' | 'register';
  title: string;
  lead: ReactNode;
}

function AuthPage({ mode, title, lead }: AuthPageProps) {
  const [params] = useSearchParams();
  const next = params.get('next');
  const { data: user } = useGetMeQuery();

  // Уже вошедшему форма не нужна
  if (user) return <Navigate to={isSafeNext(next) ? next : routes.projects} replace />;

  return (
    <>
      <SiteHeader />
      <main className={styles.page}>
        <PixelHeading as="h1" size="lg">
          {title}
        </PixelHeading>
        <p className={styles.lead}>{lead}</p>
        <DemoApiNotice />
        <AuthForm mode={mode} next={next} />
      </main>
    </>
  );
}

export function LoginPage() {
  return (
    <AuthPage
      mode="login"
      title="Вход"
      lead="Войдите, чтобы открыть свои проекты, видео и клипы."
    />
  );
}

export function RegisterPage() {
  return (
    <AuthPage
      mode="register"
      title="Регистрация"
      lead="Аккаунт нужен, чтобы ваши проекты и видео видели только вы."
    />
  );
}
