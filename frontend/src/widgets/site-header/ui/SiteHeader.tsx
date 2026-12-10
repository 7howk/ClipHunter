import { Link } from 'react-router';

import { useGetMeQuery } from '@/entities/user';
import { LogoutButton } from '@/features/auth';
import { landingAnchors, routes } from '@/shared/config';
import { ButtonLink, Logo } from '@/shared/ui';

import styles from './SiteHeader.module.css';

const NAV = [
  { hash: landingAnchors.how, label: 'Как работает' },
  { hash: landingAnchors.result, label: 'Результат' },
  { hash: landingAnchors.principles, label: 'Принципы' },
] as const;

interface SiteHeaderProps {
  /** inset — внутри hero-карточки лендинга, page — сверху обычной страницы. */
  variant?: 'inset' | 'page';
}

export function SiteHeader({ variant = 'page' }: SiteHeaderProps) {
  const { data: user, isLoading } = useGetMeQuery();

  return (
    <header className={styles.header} data-variant={variant}>
      <Link to={routes.home} className={styles.home} aria-label="ClipHunter, на главную">
        <Logo />
      </Link>
      <nav className={styles.nav} aria-label="Разделы">
        {NAV.map((item) => (
          <Link
            key={item.hash}
            to={{ pathname: routes.home, hash: item.hash }}
            className={styles.link}
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <div className={styles.account}>
        {user && (
          <>
            <span className={styles.username} title="Вы вошли как">
              {user.username}
            </span>
            <Link to={routes.projects} className={styles.link}>
              Мои проекты
            </Link>
            <Link to={routes.settings} className={styles.link}>
              Настройки
            </Link>
            <LogoutButton />
          </>
        )}
        {!user && !isLoading && (
          <ButtonLink to={routes.login} size="sm">
            Войти
          </ButtonLink>
        )}
      </div>
    </header>
  );
}
