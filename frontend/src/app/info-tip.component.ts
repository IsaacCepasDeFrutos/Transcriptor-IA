import { ChangeDetectorRef, Component, ElementRef, HostListener, Input, inject } from '@angular/core';
import { Translations } from './translations';

@Component({
  selector: 'app-info-tip',
  standalone: true,
  template: `
    <span
      class="info-tip"
      (pointerenter)="onPointerEnter($event)"
      (pointerleave)="onPointerLeave($event)"
      (focusin)="onFocusIn()"
      (focusout)="onFocusOut($event)"
      (keydown)="onKeyDown($event)"
    >
      <span class="info-tip__trigger">
        <ng-content select="[infoTrigger]"></ng-content>
        <button
          type="button"
          class="info-tip__button"
          [attr.aria-label]="translations.t('Más información sobre ') + topic"
          [attr.aria-describedby]="tooltipId"
          [attr.aria-expanded]="isOpen"
          [attr.aria-controls]="tooltipId"
          (click)="togglePinned($event)"
        >
          <span aria-hidden="true">i</span>
        </button>
      </span>
      <span
        class="info-tip__content"
        [id]="tooltipId"
        [style.left.px]="tooltipPosition.left"
        [style.top.px]="tooltipPosition.top"
        role="tooltip"
        [hidden]="!isOpen"
      >{{ explanation }}</span>
    </span>
  `,
  styleUrl: './info-tip.component.css',
})
export class InfoTipComponent {
  readonly translations = inject(Translations);
  private static nextId = 0;
  private readonly changeDetector = inject(ChangeDetectorRef);

  @Input({ required: true }) topic = '';
  @Input({ required: true }) explanation = '';

  readonly tooltipId = `transcriptor-info-${InfoTipComponent.nextId++}`;
  tooltipPosition = { left: 8, top: 8 };
  private hovered = false;
  private focused = false;
  private pinned = false;
  private dismissed = false;

  constructor(private readonly host: ElementRef<HTMLElement>) {}

  get isOpen(): boolean {
    return !this.dismissed && (this.hovered || this.focused || this.pinned);
  }

  onPointerEnter(event: PointerEvent): void {
    this.dismissed = false;
    this.hovered = event.pointerType !== 'touch';
    this.updatePosition();
  }

  onPointerLeave(event: PointerEvent): void {
    if (event.pointerType !== 'touch') {
      this.hovered = false;
      if (!this.focused) {
        this.pinned = false;
      }
    }
  }

  onFocusIn(): void {
    this.dismissed = false;
    this.focused = true;
    this.updatePosition();
  }

  @HostListener('window:resize')
  @HostListener('window:scroll')
  onViewportChange(): void {
    this.updatePosition();
  }

  onFocusOut(event: FocusEvent): void {
    this.focused = event.relatedTarget instanceof Node
      && this.host.nativeElement.contains(event.relatedTarget);
    if (!this.focused && !this.hovered) {
      this.pinned = false;
    }
  }

  onKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      this.dismissed = true;
      this.pinned = false;
      if (event.target instanceof HTMLElement) {
        event.target.blur();
      }
    }
  }

  togglePinned(event: MouseEvent): void {
    this.dismissed = false;
    this.pinned = !this.pinned;
    if (this.pinned) {
      this.updatePosition();
    }
    if (!this.pinned && event.currentTarget instanceof HTMLElement) {
      event.currentTarget.blur();
    }
  }

  private updatePosition(): void {
    if (!this.isOpen) {
      return;
    }
    window.requestAnimationFrame(() => {
      const trigger = this.host.nativeElement.querySelector<HTMLElement>('.info-tip__trigger');
      const tooltip = this.host.nativeElement.querySelector<HTMLElement>('.info-tip__content');
      if (!trigger || !tooltip || tooltip.hidden) {
        return;
      }

      const triggerRect = trigger.getBoundingClientRect();
      const tooltipRect = tooltip.getBoundingClientRect();
      const gutter = 8;
      const gap = 6;
      const maxLeft = Math.max(gutter, window.innerWidth - tooltipRect.width - gutter);
      const left = Math.min(Math.max(triggerRect.left, gutter), maxLeft);
      const below = triggerRect.bottom + gap;
      const top = below + tooltipRect.height <= window.innerHeight - gutter
        ? below
        : Math.max(gutter, triggerRect.top - tooltipRect.height - gap);

      this.tooltipPosition = { left, top };
      this.changeDetector.detectChanges();
    });
  }
}
