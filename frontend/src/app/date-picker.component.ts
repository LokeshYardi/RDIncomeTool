import { CommonModule } from '@angular/common';
import { Component, ElementRef, EventEmitter, HostListener, Input, OnChanges, Output, inject } from '@angular/core';

interface CalendarDay {
  date: Date;
  inMonth: boolean;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function pad(n: number): string {
  return String(n).padStart(2, '0');
}

function toIso(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function fromIso(iso: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
  return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
}

function toDisplay(d: Date | null): string {
  return d ? `${pad(d.getMonth() + 1)}/${pad(d.getDate())}/${d.getFullYear()}` : '';
}

/** MM/DD/YYYY text box with a calendar popup. Value is an ISO date (yyyy-mm-dd). */
@Component({
  selector: 'app-date-picker',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './date-picker.component.html',
  styleUrl: './date-picker.component.scss',
})
export class DatePickerComponent implements OnChanges {
  private readonly host = inject(ElementRef<HTMLElement>);

  @Input() value = '';
  @Input() disabled = false;
  @Input() invalid = false;
  @Output() valueChange = new EventEmitter<string>();

  readonly weekdays = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'];
  text = '';
  open = false;
  viewYear = new Date().getFullYear();
  viewMonth = new Date().getMonth();
  days: CalendarDay[] = [];

  ngOnChanges(): void {
    this.text = toDisplay(fromIso(this.value));
  }

  get monthLabel(): string {
    return `${MONTHS[this.viewMonth]} ${this.viewYear}`;
  }

  toggle(): void {
    if (this.disabled) {
      return;
    }
    if (this.open) {
      this.open = false;
      return;
    }
    const d = fromIso(this.value) ?? new Date();
    this.viewYear = d.getFullYear();
    this.viewMonth = d.getMonth();
    this.buildDays();
    this.open = true;
  }

  shiftMonth(delta: number): void {
    const d = new Date(this.viewYear, this.viewMonth + delta, 1);
    this.viewYear = d.getFullYear();
    this.viewMonth = d.getMonth();
    this.buildDays();
  }

  isSelected(d: Date): boolean {
    return toIso(d) === this.value;
  }

  pick(d: Date): void {
    this.emit(toIso(d));
    this.open = false;
  }

  onTextInput(v: string): void {
    this.text = v;
  }

  /** Accepts M/D/YYYY on blur; anything else reverts to the current value. */
  commitText(): void {
    const m = /^\s*(\d{1,2})\/(\d{1,2})\/(\d{4})\s*$/.exec(this.text);
    if (m) {
      const d = new Date(+m[3], +m[1] - 1, +m[2]);
      if (d.getMonth() === +m[1] - 1 && d.getDate() === +m[2]) {
        this.emit(toIso(d));
        return;
      }
    }
    if (!this.text.trim()) {
      this.emit('');
      return;
    }
    this.text = toDisplay(fromIso(this.value));
  }

  @HostListener('document:mousedown', ['$event'])
  onDocumentMouseDown(e: MouseEvent): void {
    if (this.open && !this.host.nativeElement.contains(e.target as Node)) {
      this.open = false;
    }
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.open = false;
  }

  private emit(iso: string): void {
    this.value = iso;
    this.text = toDisplay(fromIso(iso));
    this.valueChange.emit(iso);
  }

  private buildDays(): void {
    const first = new Date(this.viewYear, this.viewMonth, 1);
    const start = new Date(this.viewYear, this.viewMonth, 1 - first.getDay());
    this.days = Array.from({ length: 42 }, (_, i) => {
      const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
      return { date, inMonth: date.getMonth() === this.viewMonth };
    });
  }
}
