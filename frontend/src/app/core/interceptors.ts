import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';
import { ToastService } from './toast.service';

let refreshing: Promise<string | null> | null = null;

export const appKeyInterceptor: HttpInterceptorFn = (req, next) => {
  if (environment.demoMode || !environment.appKey || !req.url.includes('/api/v1')) return next(req);
  return next(req.clone({ setHeaders: { 'X-App-Key': environment.appKey } }));
};

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  if (environment.demoMode) return next(req);
  const auth = inject(AuthService);
  const router = inject(Router);
  const toast = inject(ToastService);
  const token = auth.accessToken();
  const authReq = token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req;

  return next(authReq).pipe(
    catchError((err: HttpErrorResponse) => {
      const skip = req.url.includes('/auth/login') || req.url.includes('/auth/refresh') || req.url.includes('/auth/logout');
      if (err.status !== 401 || skip) return throwError(() => err);
      refreshing ??= auth.refresh().finally(() => {
        refreshing = null;
      });
      return from(refreshing).pipe(
        switchMap((fresh) => {
          if (!fresh) {
            toast.show(token ? 'Votre session a expiré. Reconnectez-vous.' : 'Connectez-vous pour continuer.');
            if (!router.url.startsWith('/connexion')) {
              void router.navigate(['/connexion'], { queryParams: { retour: router.url } });
            }
            return throwError(() => err);
          }
          return next(req.clone({ setHeaders: { Authorization: `Bearer ${fresh}` } }));
        }),
      );
    }),
  );
};

export const visitorInterceptor: HttpInterceptorFn = (req, next) => {
  if (environment.demoMode) return next(req);
  const auth = inject(AuthService);
  const visitor = localStorage.getItem('okok_visitor_token');
  const needsVisitor =
    !auth.accessToken() &&
    (req.url.includes('/panier') || req.url.includes('/commandes') || req.url.includes('/paiements') || req.url.includes('/livraisons/suivi'));
  const cloned = needsVisitor && visitor ? req.clone({ setHeaders: { 'X-Visitor-Token': visitor } }) : req;
  return next(cloned);
};
