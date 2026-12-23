import { HttpErrorResponse } from '@angular/common/http';
import { ErrorHandler, Injectable, inject } from '@angular/core';
import { NavigationError } from '@angular/router';
import { detailOf } from './errors';
import { ToastService } from './toast.service';

const CHUNK_ERROR = /Loading chunk|dynamically imported module|Importing a module script failed/i;
export const NEW_VERSION = 'Une nouvelle version du site est disponible. Rechargez la page.';

/** Dernier filet : une erreur serveur que la page n'a pas traitée s'affiche quand même en clair. */
@Injectable()
export class GlobalErrorHandler implements ErrorHandler {
  private readonly toast = inject(ToastService);

  handleError(error: unknown): void {
    const err = (error as { rejection?: unknown })?.rejection ?? error;
    if (err instanceof HttpErrorResponse) {
      this.toast.error(detailOf(err));
      return;
    }
    const message = (err as Error)?.message || '';
    if (CHUNK_ERROR.test(message)) {
      this.toast.error(NEW_VERSION);
      return;
    }
    console.error(error);
  }
}

export function navigationErrorToast(event: NavigationError): void {
  const message = (event.error as Error)?.message || '';
  inject(ToastService).error(CHUNK_ERROR.test(message) ? NEW_VERSION : 'Cette page n’a pas pu s’ouvrir. Vérifiez votre connexion puis réessayez.');
}
