import { Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { ToastService } from './core/toast.service';
import { DemoBarComponent } from './shared/demo-bar.component';
import { IconComponent } from './shared/icon.component';
import { PaymentModeBannerComponent } from './shared/payment-mode-banner.component';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, DemoBarComponent, PaymentModeBannerComponent, IconComponent],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  readonly toast = inject(ToastService);
}
