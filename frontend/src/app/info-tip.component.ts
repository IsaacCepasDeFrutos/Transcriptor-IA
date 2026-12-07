import { Component, ElementRef, Input } from '@angular/core';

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
          [attr.aria-label]="'Más información sobre ' + topic"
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
        role="tooltip"
        [hidden]="!isOpen"
      >{{ explanation }}</span>
    </span>
  `,
  styleUrl: './info-tip.component.css',
})
export class InfoTipComponent {
  private static nextId = 0;

  @Input({ required: true }) topic = '';
  @Input({ required: true }) explanation = '';

  readonly tooltipId = `transcriptor-info-${InfoTipComponent.nextId++}`;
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
    if (!this.pinned && event.currentTarget instanceof HTMLElement) {
      event.currentTarget.blur();
    }
  }
}
