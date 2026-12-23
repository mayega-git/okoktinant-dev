import { ApplicationConfig, ErrorHandler, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideAnimations } from '@angular/platform-browser/animations';
import { provideRouter, withNavigationErrorHandler } from '@angular/router';
import { provideMotionConfig } from '@scripttype/ng-motion';
import { GlobalErrorHandler, navigationErrorToast } from './core/global-error';
import { appKeyInterceptor, authInterceptor, visitorInterceptor } from './core/interceptors';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    { provide: ErrorHandler, useClass: GlobalErrorHandler },
    provideRouter(routes, withNavigationErrorHandler(navigationErrorToast)),
    provideHttpClient(withInterceptors([appKeyInterceptor, authInterceptor, visitorInterceptor])),
    provideAnimations(),
    provideMotionConfig({
      reducedMotion: 'user',
      transition: { duration: 0.42, ease: [0.22, 1, 0.36, 1] },
    }),
  ],
};
