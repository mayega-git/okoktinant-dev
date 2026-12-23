import { Injectable, signal } from '@angular/core';

export type ToastKind = 'success' | 'error' | 'info';

export interface Toast {
  text: string;
  kind: ToastKind;
}

@Injectable({ providedIn: 'root' })
export class ToastService {
  readonly current = signal<Toast | null>(null);
  private timer: ReturnType<typeof setTimeout> | null = null;

  /** Information neutre (consigne, rappel). */
  show(text: string, kind: ToastKind = 'info'): void {
    this.current.set({ text, kind });
    if (this.timer) clearTimeout(this.timer);
    // Laisse le temps de lire : 4 s minimum, plus long pour les erreurs et les messages longs.
    const base = kind === 'error' ? 6000 : 4000;
    this.timer = setTimeout(() => this.current.set(null), Math.max(base, text.length * 60));
  }

  success(text: string): void {
    this.show(text, 'success');
  }

  error(text: string): void {
    this.show(text, 'error');
  }

  dismiss(): void {
    if (this.timer) clearTimeout(this.timer);
    this.current.set(null);
  }
}
