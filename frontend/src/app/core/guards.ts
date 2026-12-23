import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';
import { labelOf } from './labels';
import { UserRole } from './models';
import { ToastService } from './toast.service';

function toLogin(url: string) {
  inject(ToastService).show('Connectez-vous pour accéder à cette page.');
  return inject(Router).createUrlTree(['/connexion'], { queryParams: { retour: url } });
}

export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthService);
  if (auth.isLoggedIn()) return true;
  return toLogin(state.url);
};

export const passwordGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.tokens()?.doitChangerMdp || auth.profile()?.doit_changer_mdp) {
    inject(ToastService).show('Choisissez un nouveau mot de passe avant de continuer.');
    return router.parseUrl('/changer-mot-de-passe');
  }
  return true;
};

export function roleGuard(...roles: UserRole[]): CanActivateFn {
  return (_route, state) => {
    const auth = inject(AuthService);
    const router = inject(Router);
    const toast = inject(ToastService);
    const role = auth.role();
    if (!auth.isLoggedIn()) return toLogin(state.url);
    if (auth.tokens()?.doitChangerMdp || auth.profile()?.doit_changer_mdp) {
      toast.show('Choisissez un nouveau mot de passe avant de continuer.');
      return router.parseUrl('/changer-mot-de-passe');
    }
    if (role && roles.includes(role)) return true;
    toast.show(`Cet espace est réservé au profil ${labelOf(roles[0]).toLowerCase()}.`);
    return router.parseUrl(auth.homeForRole(role));
  };
}
