import { Component, input } from '@angular/core';

@Component({
  selector: 'app-logo',
  template: `
    <span class="brand" [class.on-dark]="onDark()">
      <svg width="36" height="36" viewBox="0 0 64 64" fill="none" aria-hidden="true">
        <rect width="64" height="64" rx="14" [attr.fill]="onDark() ? '#f4f3e7' : '#00473c'"/>
        <path d="M18 40c8-18 20-24 30-26-2 12-8 24-22 30-4 1.6-8-1-8-4Z" [attr.fill]="onDark() ? '#00473c' : '#f4f3e7'"/>
        <path d="M28 42c6-8 12-12 18-14" stroke="#e07a2f" stroke-width="2.4" stroke-linecap="round"/>
      </svg>
      @if (withText()) {
        <span>OkokTinent<small>{{ subtitle() }}</small></span>
      }
    </span>
  `,
  styles: `.on-dark, .on-dark small { color: #f4f1e8; }`,
})
export class LogoComponent {
  readonly withText = input(true);
  readonly subtitle = input('Okok du campus · ENSPY');
  readonly onDark = input(false);
}
