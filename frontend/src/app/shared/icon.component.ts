import { Component, input } from '@angular/core';
import {
  LucideArrowRight,
  LucideBell,
  LucideBike,
  LucideCheck,
  LucideChevronLeft,
  LucideClock,
  LucideClipboardList,
  LucideFlame,
  LucideHouse,
  LucideLeaf,
  LucideLayoutDashboard,
  LucideLogOut,
  LucideMapPinned,
  LucideMenu,
  LucideMinus,
  LucidePackage,
  LucidePhone,
  LucidePlus,
  LucideSearch,
  LucideSettings,
  LucideShoppingBag,
  LucideStar,
  LucideStore,
  LucideTrash2,
  LucideTriangleAlert,
  LucideUser,
  LucideUsers,
  LucideImagePlus,
  LucideUtensils,
  LucideWallet,
  LucideEye,
  LucideEyeOff,
  LucideSendHorizontal,
  LucideSparkles,
  LucideX,
  LucideCircleCheck,
  LucideInfo,
} from '@lucide/angular';

@Component({
  selector: 'app-icon',
  imports: [
    LucideArrowRight, LucideBell, LucideBike, LucideCheck, LucideChevronLeft, LucideClock, LucideClipboardList,
    LucideFlame, LucideHouse, LucideLeaf,
    LucideLayoutDashboard, LucideLogOut, LucideMapPinned, LucideMenu, LucideMinus, LucidePackage, LucidePhone,
    LucidePlus, LucideSearch, LucideSettings, LucideShoppingBag, LucideStar, LucideStore,
    LucideTrash2, LucideTriangleAlert, LucideUser, LucideUsers, LucideUtensils, LucideWallet,
    LucideImagePlus, LucideEye, LucideEyeOff, LucideSendHorizontal, LucideSparkles, LucideX,
    LucideCircleCheck, LucideInfo,
  ],
  template: `
    @switch (name()) {
      @case ('house') { <svg lucideHouse [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('bag') { <svg lucideShoppingBag [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('user') { <svg lucideUser [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('bike') { <svg lucideBike [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('map') { <svg lucideMapPinned [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('phone') { <svg lucidePhone [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('bell') { <svg lucideBell [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('search') { <svg lucideSearch [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('plus') { <svg lucidePlus [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('minus') { <svg lucideMinus [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('star') { <svg lucideStar [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('store') { <svg lucideStore [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('package') { <svg lucidePackage [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('users') { <svg lucideUsers [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('settings') { <svg lucideSettings [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('dash') { <svg lucideLayoutDashboard [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('list') { <svg lucideClipboardList [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('wallet') { <svg lucideWallet [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('food') { <svg lucideUtensils [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('alert') { <svg lucideTriangleAlert [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('check') { <svg lucideCheck [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('back') { <svg lucideChevronLeft [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('menu') { <svg lucideMenu [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('logout') { <svg lucideLogOut [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('clock') { <svg lucideClock [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('leaf') { <svg lucideLeaf [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('flame') { <svg lucideFlame [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('arrow') { <svg lucideArrowRight [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('trash') { <svg lucideTrash2 [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('image') { <svg lucideImagePlus [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('eye') { <svg lucideEye [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('eye-off') { <svg lucideEyeOff [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('send') { <svg lucideSendHorizontal [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('sparkles') { <svg lucideSparkles [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('close') { <svg lucideX [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('check-circle') { <svg lucideCircleCheck [size]="size()" [strokeWidth]="1.8"></svg> }
      @case ('info') { <svg lucideInfo [size]="size()" [strokeWidth]="1.8"></svg> }
    }
  `,
  styles: `:host { display: inline-flex; line-height: 0; pointer-events: none; }`,
})
export class IconComponent {
  readonly name = input.required<string>();
  readonly size = input(20);
}
