import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, finalize, switchMap } from 'rxjs';
import {
  ApiService,
  FetchCountyResponse,
  ImportResponse,
  MapVoyagerResponse,
  PopulateResponse,
} from './api.service';
import { DatePickerComponent } from './date-picker.component';
import { HelpManualComponent } from './help-manual.component';
import { CREATED_BY_KEY, PackageDetails, todayIso } from './package-details-dialog.component';
import {
  BuildingRow,
  COLUMN_LABELS,
  DUPLICATE_RENT_LIMIT,
  GRID_COLUMNS,
  GridColumn,
  rowCell,
  setRowCell,
} from './models';
import { YARDI_LOGO_WHITE_DATA_URL } from './yardi-logo';

const DEFAULT_PAGE_SIZE = 100;
const SEARCH_DEBOUNCE_MS = 250;
/** Code-dropdown value meaning "every building except duplicates". */
const UNIQUE_FILTER = '__unique__';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule, HelpManualComponent, DatePickerComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.scss',
})
export class AppComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly collator = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true });

  readonly title = 'RD Income Limit Package Generator';
  readonly appSubtitle =
    'Import buildings, map Voyager RD filter, populate USDA RD income limits (2020–2026), and export SQL packages.';
  readonly wizardSteps = [
    { id: 'list', label: 'List Buildings' },
    { id: 'county-map', label: 'Fetch County & Map Voyager' },
    { id: 'populate', label: 'Populate Template' },
    { id: 'generate', label: 'Generate Package' },
  ] as const;
  readonly rentSheetTitle = 'RD income limit sheet (2020–2026)';
  readonly rentSheetSubtitle =
    'Preview limits by RD code before generating the Voyager package. Use the RD Code dropdown when several metro areas apply.';

  footerStatus = 'Ready | System is ready for your next action.';
  footerStatusTone: 'ready' | 'busy' | 'error' = 'ready';
  readonly columnLabels = COLUMN_LABELS;
  readonly gridColumns = GRID_COLUMNS;
  private readonly listStepColumns = GRID_COLUMNS.filter(
    (c) => c !== 'hud_area' && c !== 'voyager_hud' && c !== 'home_code',
  );

  wizardStep = 0;
  maxWizardStep = 0;
  private stepMessages = new Map<number, { info: string[]; warnings: string[] }>();

  busy = false;
  backendOk = false;

  statusMessage = '';
  errorMessage = '';
  infoMessages: string[] = [];
  warningMessages: string[] = [];

  manualOpen = false;
  pkgClientName = '';
  pkgCaseId = '';
  pkgCreatedBy = '';
  pkgCreationDate = todayIso();
  pkgTried = false;
  readonly packageFileName = 'ss_RD_Insert_Income_Limits.pkg';

  readonly logoUrl = YARDI_LOGO_WHITE_DATA_URL;

  rows: BuildingRow[] = [];
  viewRows: BuildingRow[] = [];
  pagedRows: BuildingRow[] = [];
  stats = { total: 0, mapped: 0, readyExport: 0 };
  stateFilterOptions: string[] = [];
  homeCodeFilterOptions: string[] = [];

  searchText = '';
  filterState = '';
  filterHomeCode = '';
  sortCol: string | null = null;
  sortReverse = false;

  page = 1;
  pageSize = DEFAULT_PAGE_SIZE;
  readonly pageSizes = [50, 100, 250, 500];

  homeCodes: string[] = [];
  selectedCode = '';
  rentColumns: string[] = [];
  rentRows: Record<string, unknown>[] = [];
  previewLoading = false;

  toastMessage: string | null = null;

  private dirty = false;
  private searchTimer: ReturnType<typeof setTimeout> | undefined;
  private toastTimer: ReturnType<typeof setTimeout> | undefined;
  private previewSub: Subscription | null = null;

  ngOnInit(): void {
    try {
      this.pkgCreatedBy = localStorage.getItem(CREATED_BY_KEY) ?? '';
    } catch {
      /* storage unavailable */
    }
    this.api.health().subscribe({
      next: () => (this.backendOk = true),
      error: () => (this.backendOk = false),
    });
    this.api.createSession().subscribe({
      next: (s) => {
        this.api.setSession(s.session_id);
        this.infoMessages = [];
      },
      error: (e) => this.showError(ApiService.formatError(e)),
    });
  }

  ngOnDestroy(): void {
    clearTimeout(this.searchTimer);
    clearTimeout(this.toastTimer);
    this.previewSub?.unsubscribe();
  }

  showToast(message: string): void {
    clearTimeout(this.toastTimer);
    this.toastMessage = message;
    this.toastTimer = setTimeout(() => {
      this.toastMessage = null;
    }, 4500);
  }

  get displayInfoMessages(): string[] {
    return this.infoMessages.filter((m) => !/^session ready\.?$/i.test(m.trim()));
  }

  get successBanner(): string | null {
    if (this.statusMessage || this.errorMessage) {
      return null;
    }
    // No green info banner on Fetch County & Map Voyager or Populate Template (steps 2–3).
    if (this.wizardStep === 1 || this.wizardStep === 2) {
      return null;
    }
    const msgs = this.displayInfoMessages;
    return msgs.length ? msgs.join(' ') : null;
  }

  get buildingStats(): { total: number; mapped: number; readyExport: number } {
    return this.stats;
  }

  get showFooterStatusText(): boolean {
    return this.footerStatusTone !== 'ready' || !/^ready\s*\|/i.test(this.footerStatus.trim());
  }

  get totalPages(): number {
    return Math.max(1, Math.ceil(this.viewRows.length / this.pageSize));
  }

  get rangeStart(): number {
    return this.viewRows.length ? (this.page - 1) * this.pageSize + 1 : 0;
  }

  get rangeEnd(): number {
    return Math.min(this.page * this.pageSize, this.viewRows.length);
  }

  get visibleGridColumns(): readonly GridColumn[] {
    return this.wizardStep === 0 ? this.listStepColumns : this.gridColumns;
  }

  get hasCountyData(): boolean {
    return this.rows.some((r) => (r.county || '').trim() || (r.county_town || '').trim());
  }

  get canWizardBack(): boolean {
    return !this.busy && this.wizardStep > 0;
  }

  get canWizardNext(): boolean {
    if (this.busy || this.wizardStep >= this.wizardSteps.length - 1) {
      return false;
    }
    return this.isWizardStepComplete(this.wizardStep);
  }

  private refreshDerived(): void {
    let mapped = 0;
    const states = new Set<string>();
    const codes = new Set<string>();
    for (const r of this.rows) {
      if (this.rowStatus(r) === 'mapped') {
        mapped++;
      }
      const st = (r.state || '').trim();
      if (st) {
        states.add(st);
      }
      const code = (r.home_code || '').trim();
      if (code) {
        codes.add(code);
      }
    }
    this.stats = { total: this.rows.length, mapped, readyExport: mapped };
    this.stateFilterOptions = [...states].sort();
    this.homeCodeFilterOptions = [...codes].sort();
    if (this.filterState && !states.has(this.filterState)) {
      this.filterState = '';
    }
    if (this.filterHomeCode && this.filterHomeCode !== UNIQUE_FILTER && !codes.has(this.filterHomeCode)) {
      this.filterHomeCode = '';
    }
  }

  private refreshView(): void {
    const q = this.searchText.trim().toLowerCase();
    const listStep = this.wizardStep === 0;
    const homeFilter = listStep ? '' : this.filterHomeCode;
    const columns = this.visibleGridColumns;
    let list = this.rows;
    if (q || this.filterState || homeFilter) {
      list = list.filter((r) => {
        if (this.filterState && r.state !== this.filterState) {
          return false;
        }
        if (homeFilter === UNIQUE_FILTER) {
          if ((r.home_code || '').trim() === DUPLICATE_RENT_LIMIT) {
            return false;
          }
        } else if (homeFilter && r.home_code !== homeFilter) {
          return false;
        }
        return !q || columns.some((c) => rowCell(r, c).toLowerCase().includes(q));
      });
    }
    if (this.sortCol && columns.includes(this.sortCol as GridColumn)) {
      const col = this.sortCol as GridColumn;
      const rev = this.sortReverse ? -1 : 1;
      list = [...list].sort((a, b) => this.collator.compare(rowCell(a, col), rowCell(b, col)) * rev);
    }
    this.viewRows = list;
    this.page = Math.min(Math.max(1, this.page), this.totalPages);
    const start = (this.page - 1) * this.pageSize;
    this.pagedRows = list.slice(start, start + this.pageSize);
  }

  private refreshAll(): void {
    this.refreshDerived();
    this.refreshView();
  }

  private applyRows(rows: BuildingRow[]): void {
    this.rows = rows;
    this.dirty = false;
    this.page = 1;
    this.refreshAll();
  }

  onSearchInput(): void {
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => {
      this.page = 1;
      this.refreshView();
    }, SEARCH_DEBOUNCE_MS);
  }

  onFilterChange(): void {
    this.page = 1;
    this.refreshView();
  }

  addBuilding(): void {
    if (this.busy) {
      return;
    }
    this.rows.push({
      address: '',
      city: '',
      state: '',
      zip: '',
      county: '',
      county_town: '',
      building_id: '',
      hud_area: '',
      voyager_hud: '',
      home_code: '',
    });
    this.dirty = true;
    this.searchText = '';
    this.filterState = '';
    this.filterHomeCode = '';
    this.sortCol = null;
    this.sortReverse = false;
    this.refreshDerived();
    this.page = Math.max(1, Math.ceil(this.rows.length / this.pageSize));
    this.refreshView();
  }

  clearTableFilters(): void {
    this.searchText = '';
    this.filterState = '';
    this.filterHomeCode = '';
    this.page = 1;
    this.refreshView();
  }

  onSort(col: string): void {
    if (this.sortCol === col) {
      this.sortReverse = !this.sortReverse;
    } else {
      this.sortCol = col;
      this.sortReverse = false;
    }
    this.page = 1;
    this.refreshView();
  }

  goToPage(p: number): void {
    this.page = Math.min(Math.max(1, p), this.totalPages);
    this.refreshView();
  }

  onPageSizeChange(): void {
    this.page = 1;
    this.refreshView();
  }

  isWizardStepComplete(index: number): boolean {
    if (index < this.wizardStep) {
      return true;
    }
    if (index > this.wizardStep) {
      return false;
    }
    switch (index) {
      case 0:
        return this.rows.length > 0;
      case 1:
        return this.hasCountyData && this.stats.mapped > 0;
      case 2:
        return this.homeCodes.length > 0;
      default:
        return false;
    }
  }

  goWizardStep(index: number): void {
    if (this.busy || index < 0 || index >= this.wizardSteps.length) {
      return;
    }
    if (index > this.maxWizardStep && index !== this.wizardStep) {
      return;
    }
    if (this.dirty) {
      this.onCellBlur();
    }
    this.switchWizardStep(index);
  }

  private switchWizardStep(index: number): void {
    if (index === this.wizardStep) {
      return;
    }
    this.stepMessages.set(this.wizardStep, {
      info: [...this.infoMessages],
      warnings: [...this.warningMessages],
    });
    this.wizardStep = index;
    this.refreshView();
    const saved = this.stepMessages.get(index);
    this.infoMessages = saved ? [...saved.info] : [];
    this.warningMessages = saved ? [...saved.warnings] : [];
    this.errorMessage = '';
  }

  wizardBack(): void {
    if (!this.canWizardBack) {
      return;
    }
    this.goWizardStep(this.wizardStep - 1);
  }

  wizardNext(): void {
    if (this.busy) {
      return;
    }
    if (!this.canWizardNext) {
      this.explainWizardAdvanceBlock();
      return;
    }
    if (this.dirty) {
      this.onCellBlur();
    }
    const next = this.wizardStep + 1;
    const firstVisit = next > this.maxWizardStep;
    this.switchWizardStep(next);
    this.maxWizardStep = Math.max(this.maxWizardStep, next);
    if (firstVisit || !this.isStepDataReady(next)) {
      this.runWizardStepAction(next, firstVisit);
    }
  }

  private isStepDataReady(index: number): boolean {
    switch (index) {
      case 1:
        return this.hasCountyData && this.stats.mapped > 0;
      case 2:
        return this.homeCodes.length > 0;
      default:
        return false;
    }
  }

  private runWizardStepAction(index: number, firstVisit: boolean): void {
    switch (index) {
      case 1:
        if (!firstVisit && this.hasCountyData) {
          this.mapVoyager();
        } else {
          this.fetchCounty();
        }
        break;
      case 2:
        this.populateRent();
        break;
      default:
        break;
    }
  }

  private explainWizardAdvanceBlock(): void {
    switch (this.wizardStep) {
      case 0:
        this.showError('Import buildings first: click List Building Details.');
        break;
      case 1:
        if (!this.hasCountyData) {
          this.showError(
            'No row has a County Name or County Town yet. Click Fetch County / HUD first, or type them into the table.',
          );
        } else {
          this.showError(
            'No buildings are mapped to an RD code yet. Click Map Voyager (Filter), or fix county / town values and try again.',
          );
        }
        break;
      case 2:
        this.showError('Run Populate Template first.');
        break;
      default:
        break;
    }
  }

  openHelp(): void {
    this.manualOpen = true;
  }

  isDuplicateRow(row: BuildingRow): boolean {
    return (row.home_code || '').trim() === DUPLICATE_RENT_LIMIT;
  }

  rowStatus(row: BuildingRow): 'mapped' | 'review' {
    const code = (row.home_code || '').trim();
    if (!code || code === DUPLICATE_RENT_LIMIT) {
      return 'review';
    }
    return 'mapped';
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = input.files ? Array.from(input.files) : [];
    input.value = '';
    if (!files.length || this.busy) {
      return;
    }
    this.runOp(
      'Importing compliance data…',
      () => this.api.importFiles(files),
      (res: ImportResponse) => {
        this.applyRows(res.rows);
        this.homeCodes = [];
        this.selectedCode = '';
        this.rentColumns = [];
        this.rentRows = [];
        if (res.rows.length) {
          this.maxWizardStep = Math.max(this.maxWizardStep, 0);
          this.showToast('Buildings listed.');
        }
        this.applyMessages([], res.warning_messages ?? []);
      },
      false,
    );
  }

  private persistGridEdits(): void {
    if (!this.rows.length || this.busy || !this.dirty) {
      return;
    }
    this.api.saveBuildings(this.rows).subscribe({
      next: () => (this.dirty = false),
      error: (e) => this.showError(ApiService.formatError(e)),
    });
  }

  onCellBlur(): void {
    if (this.dirty) {
      this.refreshDerived();
      this.persistGridEdits();
    }
  }

  fetchCounty(): void {
    if (!this.rows.length) {
      this.showError('Import or add buildings first.');
      return;
    }
    this.runOp('Fetching county / HUD information…', () => this.api.fetchCounty(), (res: FetchCountyResponse) => {
      this.rows = res.rows;
      this.filterHomeCode = UNIQUE_FILTER;
      this.applyMessages(res.info_messages ?? [], res.warning_messages ?? []);
      this.refreshAll();
      if (this.wizardStep === 1 && this.hasCountyData) {
        this.mapVoyagerAfterFetch();
      }
    });
  }

  private mapVoyagerAfterFetch(): void {
    const fetchInfo = [...this.infoMessages];
    const fetchWarnings = [...this.warningMessages];
    this.runOp('Mapping Voyager data…', () => this.api.mapVoyager(), (res: MapVoyagerResponse) => {
      this.rows = res.rows;
      this.refreshAll();
      this.applyMessages(
        [...fetchInfo, ...(res.info_messages ?? [])],
        [...fetchWarnings, ...(res.warning_messages ?? [])],
      );
    });
  }

  mapVoyager(): void {
    if (!this.rows.length) {
      this.showError('No rows to map.');
      return;
    }
    if (!this.hasCountyData) {
      this.showError(
        'No row has a County Name or County Town yet. Click Fetch County / HUD first, or type them into the table.',
      );
      return;
    }
    this.runOp('Mapping Voyager data…', () => this.api.mapVoyager(), (res: MapVoyagerResponse) => {
      this.rows = res.rows;
      this.refreshAll();
      this.applyMessages(res.info_messages ?? [], res.warning_messages ?? []);
    });
  }

  populateRent(): void {
    if (!this.rows.length) {
      this.showError('No building rows.');
      return;
    }
    this.runOp('Populating income limits…', () => this.api.populateRent(), (res: PopulateResponse) => {
      this.homeCodes = res.home_codes;
      this.rentColumns = [];
      this.rentRows = [];
      if (this.homeCodes.length) {
        this.selectedCode = this.homeCodes[0];
        this.loadPreview(this.selectedCode);
        this.maxWizardStep = Math.max(this.maxWizardStep, 2);
      } else {
        this.selectedCode = '';
      }
      const warnings = [...(res.warning_messages ?? [])];
      if (!this.homeCodes.length) {
        warnings.unshift(
          'No RD codes could be loaded. Run Fetch County / HUD and Map Voyager (Filter) first, then try again.',
        );
      }
      this.applyMessages(res.info_messages ?? [], warnings);
    });
  }

  onCodeChange(): void {
    if (this.selectedCode) {
      this.loadPreview(this.selectedCode);
    }
  }

  loadPreview(code: string): void {
    this.previewSub?.unsubscribe();
    this.previewLoading = true;
    this.previewSub = this.api
      .rentPreview(code)
      .pipe(finalize(() => (this.previewLoading = false)))
      .subscribe({
        next: (p) => {
          this.rentColumns = p.columns;
          this.rentRows = p.rows;
        },
        error: (e) => this.showError(ApiService.formatError(e)),
      });
  }

  generatePackage(): void {
    if (this.busy) {
      return;
    }
    if (!this.homeCodes.length) {
      this.showError('Run Populate Template first.');
      return;
    }
    this.pkgTried = true;
    if (!this.pkgClientName.trim() || !this.pkgCaseId.trim() || !this.pkgCreatedBy.trim() || !this.pkgCreationDate) {
      return;
    }
    try {
      localStorage.setItem(CREATED_BY_KEY, this.pkgCreatedBy.trim());
    } catch {
      /* ignore */
    }
    this.runGeneratePackage({
      client_name: this.pkgClientName.trim(),
      case_id: this.pkgCaseId.trim(),
      created_by: this.pkgCreatedBy.trim(),
      creation_date: this.pkgCreationDate,
    });
  }

  finishWizard(): void {
    this.clearAll();
  }

  private runGeneratePackage(details: PackageDetails): void {
    if (this.busy) {
      return;
    }
    this.busy = true;
    this.statusMessage = 'Generating package…';
    this.setFooterBusy('Generate Package');
    this.errorMessage = '';
    this.api
      .generatePackage(details)
      .pipe(
        switchMap((resp) => {
          const blob = resp.body;
          const name = resp.headers.get('X-Package-Filename') || this.packageFileName;
          if (blob) {
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = name;
            a.click();
            URL.revokeObjectURL(url);
          }
          return this.api.packageLastMeta();
        }),
        finalize(() => (this.busy = false)),
      )
      .subscribe({
        next: (meta) => {
          this.statusMessage = '';
          this.setFooterComplete('Generate Package');
          this.applyMessages(meta.info_messages ?? [], meta.warning_messages ?? []);
        },
        error: (e) => {
          this.statusMessage = '';
          this.setFooterFailed('Generate Package');
          this.showError(ApiService.formatError(e));
        },
      });
  }

  clearAll(): void {
    if (this.busy) {
      return;
    }
    if (this.rows.length && !confirm('Clear all building rows and income limit data?')) {
      return;
    }
    this.runOp(
      'Clearing…',
      () => this.api.clearBuildings(),
      () => {
        this.applyRows([]);
        this.clearTableFilters();
        this.homeCodes = [];
        this.selectedCode = '';
        this.rentColumns = [];
        this.rentRows = [];
        this.wizardStep = 0;
        this.maxWizardStep = 0;
        this.stepMessages.clear();
        this.pkgTried = false;
        this.pkgClientName = '';
        this.pkgCaseId = '';
        this.pkgCreationDate = todayIso();
        this.applyMessages(['Cleared.'], []);
      },
      false,
    );
  }

  private runOp<T>(
    label: string,
    call: () => import('rxjs').Observable<T>,
    onOk: (v: T) => void,
    flushEdits = true,
  ): void {
    if (this.busy) {
      return;
    }
    const execute = (): void => {
      this.busy = true;
      this.statusMessage = label;
      this.setFooterBusy(label);
      this.errorMessage = '';
      call()
        .pipe(finalize(() => (this.busy = false)))
        .subscribe({
          next: (v) => this.finishRunOp(label, v, onOk),
          error: (e) => this.failRunOp(label, e),
        });
    };
    if (flushEdits && this.dirty && this.rows.length) {
      this.api.saveBuildings(this.rows).subscribe({
        next: () => {
          this.dirty = false;
          execute();
        },
        error: (e) => this.showError(ApiService.formatError(e)),
      });
      return;
    }
    execute();
  }

  private finishRunOp<T>(label: string, v: T, onOk: (v: T) => void): void {
    this.statusMessage = '';
    try {
      onOk(v);
      this.setFooterComplete(label);
    } catch (e) {
      this.setFooterFailed(label);
      this.showError(ApiService.formatError(e));
    }
  }

  private failRunOp(label: string, e: unknown): void {
    this.statusMessage = '';
    this.setFooterFailed(label);
    this.showError(ApiService.formatError(e));
  }

  private setFooterBusy(label: string): void {
    this.footerStatusTone = 'busy';
    this.footerStatus = `${label}…`;
  }

  private setFooterComplete(label: string): void {
    this.footerStatusTone = 'ready';
    this.footerStatus = `${label} complete`;
  }

  private setFooterFailed(label: string): void {
    this.footerStatusTone = 'error';
    this.footerStatus = `${label} failed`;
  }

  private applyMessages(info: string[], warnings: string[]): void {
    this.infoMessages = info.filter(Boolean);
    this.warningMessages = warnings.filter(Boolean);
    this.errorMessage = '';
  }

  private showError(msg: string): void {
    this.errorMessage = msg;
    this.infoMessages = [];
    this.warningMessages = [];
  }

  cellValue(row: BuildingRow, col: string): string {
    return rowCell(row, col as GridColumn);
  }

  setCell(row: BuildingRow, col: string, value: string): void {
    setRowCell(row, col as GridColumn, value);
    this.dirty = true;
  }

  formatRentCell(v: unknown): string {
    if (v == null) {
      return '';
    }
    return String(v);
  }

  isNumericRentColumn(col: string): boolean {
    const c = col.toLowerCase().replace(/\s+/g, '_');
    return c === 'year' || /^climit\d/i.test(c) || /^limit/i.test(c);
  }

  rentColumnLabel(col: string): string {
    const m = /^climit\s*_?(\d+)$/i.exec(col.trim());
    if (m) {
      return `${m[1]} Person Limit`;
    }
    if (/[_]/.test(col) && col === col.toLowerCase()) {
      return col.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
    }
    return col;
  }

  isRentGroupStart(col: string): boolean {
    return /^climit\s*_?1$/i.test(col.trim());
  }

  isWideRentColumn(col: string): boolean {
    return /metro|effective date|expiration/i.test(col);
  }
}