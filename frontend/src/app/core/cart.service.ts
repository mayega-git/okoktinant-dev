import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class CartService {
  readonly count = signal(0);

  setFromLines(lignes: Array<{ quantite: number }> | undefined): void {
    this.count.set((lignes || []).reduce((sum, ligne) => sum + ligne.quantite, 0));
  }
}
