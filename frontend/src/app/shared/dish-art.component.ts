import { Component, effect, input, signal } from '@angular/core';
import { dishPhoto } from '../core/dish';

@Component({
  selector: 'app-dish-art',
  template: `<img [src]="src()" [alt]="label()" loading="lazy" decoding="async" width="640" height="640" (load)="onLoad($event)" (error)="useFallback()" />`,
  styles: `
    :host { display: block; width: 100%; height: 100%; }
    img { width: 100%; height: 100%; object-fit: cover; }
  `,
})
export class DishArtComponent {
  readonly kind = input('blanc');
  readonly label = input('Plat OkokTinent');
  readonly imageUrl = input('');
  readonly src = signal('');
  private fallbackUsed = false;

  constructor() {
    effect(() => {
      this.fallbackUsed = false;
      this.src.set(dishPhoto(`${this.kind()} ${this.label()}`, this.imageUrl()));
    });
  }

  onLoad(event: Event): void {
    const img = event.target as HTMLImageElement;
    if (this.fallbackUsed || !this.imageUrl()) return;
    if (img.naturalWidth > 0 && img.naturalWidth < 280) this.useFallback();
  }

  useFallback(): void {
    if (this.fallbackUsed) return;
    this.fallbackUsed = true;
    this.src.set(dishPhoto(`${this.kind()} ${this.label()}`));
  }
}
