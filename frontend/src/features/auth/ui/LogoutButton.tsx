import { LogOut } from 'lucide-react';
import { useNavigate } from 'react-router';

import { useLogoutMutation } from '@/entities/user';
import { routes } from '@/shared/config';
import { Button } from '@/shared/ui';

/** Выход: backend гасит сессию, клиент сбрасывает весь кеш и уходит на главную. */
export function LogoutButton() {
  const navigate = useNavigate();
  const [logout, { isLoading }] = useLogoutMutation();

  const onClick = async () => {
    await logout();
    void navigate(routes.home);
  };

  return (
    <Button
      variant="text"
      size="sm"
      icon={<LogOut />}
      onClick={() => void onClick()}
      loading={isLoading}
    >
      Выйти
    </Button>
  );
}
