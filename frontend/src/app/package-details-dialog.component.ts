import { CommonModule } from '@angular/common';
import { AfterViewInit, Component, ElementRef, EventEmitter, HostListener, Input, Output, ViewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';

/** Reference details that are written into the //NOTES header of the generated package. */
export interface PackageDetails {
  client_name: string;
  case_id: string;
  created_by: string;
  /** ISO date (yyyy-mm-dd). */
  creation_date: string;
}

export const CREATED_BY_KEY = 'pkgDetails.createdBy';

export function todayIso(): string {
  const d = new Date();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

@Component({
  selector: 'app-package-details-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './package-details-dialog.component.html',
  styleUrl: './package-details-dialog.component.scss',
})
export class PackageDetailsDialogComponent implements AfterViewInit {
  /** Default file name shown in the footer. */
  @Input() outputFile = '';
  @Output() submitted = new EventEmitter<PackageDetails>();
  @Output() cancelled = new EventEmitter<void>();

  @ViewChild('firstField') private firstField?: ElementRef<HTMLInputElement>;

  clientName = '';
  caseId = '';
  createdBy = '';
  creationDate = todayIso();
  tried = false;

  constructor() {
    try {
      this.createdBy = localStorage.getItem(CREATED_BY_KEY) ?? '';
    } catch {
      /* storage unavailable: leave blank */
    }
  }

  ngAfterViewInit(): void {
    setTimeout(() => this.firstField?.nativeElement.focus());
  }

  get clientError(): boolean {
    return this.tried && !this.clientName.trim();
  }

  get caseError(): boolean {
    return this.tried && !this.caseId.trim();
  }

  get createdByError(): boolean {
    return this.tried && !this.createdBy.trim();
  }

  get dateError(): boolean {
    return this.tried && !this.creationDate;
  }

  submit(): void {
    this.tried = true;
    if (!this.clientName.trim() || !this.caseId.trim() || !this.createdBy.trim() || !this.creationDate) {
      return;
    }
    try {
      localStorage.setItem(CREATED_BY_KEY, this.createdBy.trim());
    } catch {
      /* ignore */
    }
    this.submitted.emit({
      client_name: this.clientName.trim(),
      case_id: this.caseId.trim(),
      created_by: this.createdBy.trim(),
      creation_date: this.creationDate,
    });
  }

  cancel(): void {
    this.cancelled.emit();
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.cancel();
  }
}
