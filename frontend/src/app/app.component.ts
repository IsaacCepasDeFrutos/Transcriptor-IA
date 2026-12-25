import { HttpErrorResponse, HttpEventType, HttpResponse } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, ElementRef, NgZone, OnDestroy, OnInit, ViewChild, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, filter, firstValueFrom, fromEvent, interval, merge, throttleTime } from 'rxjs';
import { InfoTipComponent } from './info-tip.component';
import { Translations } from './translations';
import {
  AppState,
  QueueScope,
  TranscriptionApiService,
  TranscriptionJob,
  TranscriptionSettings,
} from './transcription-api.service';

const DEFAULT_SETTINGS: TranscriptionSettings = {
  preset: 'balanced',
  model: 'small',
  format: 'TXT',
  style: 'PLAIN',
  language: 'auto',
  temperature: 0,
  beam_size: 5,
  segment_videos: false,
  auto_correct: true,
  correction_model: 'small',
  idle_enabled: true,
  idle_minutes: 15,
};

const ACTIVE_STATUSES = new Set(['queued', 'running', 'paused', 'cancelling']);
const CLIENT_HEARTBEAT_MS = 15_000;
type Choice = 'back' | 'confirm' | 'wait';
const THEME_COOKIE = 'transcriptor-ui-theme';
const MEDIA_EXTENSIONS = new Set([
  'wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'opus', 'wma', 'aiff', 'aif', 'amr', 'ac3',
  'mka', 'mpa', 'mp2', 'caf', 'mp4', 'm4v', 'mov', 'mkv', 'avi', 'wmv', 'flv', 'webm',
  'mpeg', 'mpg', '3gp', '3g2', 'ts', 'm2ts', 'mts',
]);

type Text = { key: string; params?: Record<string, string | number | Text> } | { raw: string };
const text = (key: string, params?: Record<string, string | number | Text>): Text => ({ key, params });
const raw = (value: string): Text => ({ raw: value });
const lookup = (labels: Record<string, string>, code: string): string | undefined =>
  Object.prototype.hasOwnProperty.call(labels, code) ? labels[code] : undefined;

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule, InfoTipComponent],
  templateUrl: './app.component.html',
})
export class AppComponent implements OnInit, OnDestroy {
  readonly translations = inject(Translations);
  readonly t = (key: string, params?: Record<string, string | number>): string => this.translations.t(key, params);

  render(value: Text): string {
    if ('raw' in value) return value.raw;
    const params: Record<string, string | number> = {};
    for (const [name, param] of Object.entries(value.params ?? {})) {
      params[name] = typeof param === 'object' ? this.render(param) : param;
    }
    return this.t(value.key, params);
  }

  applyPreset(): void {
    const presets: Record<string, { model: string; beam_size: number; temperature: number }> = {
      fast: { model: 'tiny', beam_size: 1, temperature: 0 },
      balanced: { model: 'small', beam_size: 5, temperature: 0 },
      quality: { model: 'medium', beam_size: 5, temperature: 0 },
    };
    const options = presets[this.settings.preset];
    if (options) Object.assign(this.settings, options);
  }

  private readonly api = inject(TranscriptionApiService);
  private readonly changes = inject(ChangeDetectorRef);
  private readonly zone = inject(NgZone);
  private subscriptions!: Subscription;
  private channel?: BroadcastChannel;
  private countdownEnd?: number;
  private refreshing = false;
  private initialized = false;
  private connectionErrorMessage: Text | null = null;
  private readonly clientId = crypto.randomUUID();
  @ViewChild('confirmation') private confirmation!: ElementRef<HTMLDialogElement>;
  private resolveChoice?: (choice: Choice) => void;
  private previousFocus?: HTMLElement;
  dialogTitle = '';
  dialogMessage = '';
  allowWait = false;
  @ViewChild('filesInput') private filesInput?: ElementRef<HTMLInputElement>;
  @ViewChild('folderInput') private folderInput?: ElementRef<HTMLInputElement>;

  state: AppState = {
    jobs: [], settings: DEFAULT_SETTINGS, active_id: null,
    lifecycle: { phase: 'running', reason: null, busy: false, remaining_seconds: null },
    correction_models: {}, whisper_models: {},
    model_download: {
      status: 'idle', phase: 'idle', model: null, error: null, message: '',
      completed_files: 0, total_files: null, elapsed_seconds: 0, inactive_seconds: 0, logs: [],
    },
  };
  settings: TranscriptionSettings = { ...DEFAULT_SETTINGS };
  selectedFiles: File[] = [];
  skippedFileCount = 0;
  skippedFileExamples: string[] = [];
  folderSelectionEmpty = false;
  readonly folderSelectionSupported = 'webkitdirectory' in document.createElement('input');
  notice: Text[] = [];
  noticeIsError = false;
  settingsStatus = '';
  uploadProgress: Text | null = null;
  uploading = false;
  savingSettings = false;
  requestingCorrectionDownload = false;
  correctionModelRequestError: Text | null = null;
  removingModel: 'whisper' | 'correction' | null = null;
  modelRemovalStatus: Record<'whisper' | 'correction', Text | null> = { whisper: null, correction: null };
  modelRemovalError = { whisper: false, correction: false };
  shuttingDown = false;
  closed = false;
  draggingFiles = false;
  darkMode = false;
  connectionState: 'connecting' | 'connected' | 'disconnected' = 'connecting';

  ngOnInit(): void {
    this.subscriptions = new Subscription();
    this.darkMode = this.readThemeCookie() === 'dark';
    this.applyTheme();
    if (typeof BroadcastChannel !== 'undefined') {
      this.channel = new BroadcastChannel('transcriptor-lifecycle');
      this.channel.onmessage = event => {
        if (event.data === 'closed') this.showClosed();
      };
    }
    this.sendHeartbeat(true);
    void this.refresh();
    this.subscriptions.add(interval(1000).subscribe(() => void this.refresh()));
    this.subscriptions.add(interval(CLIENT_HEARTBEAT_MS).subscribe(() => this.sendHeartbeat()));
    this.zone.runOutsideAngular(() => {
      const events = ['pointerdown', 'pointermove', 'touchstart', 'keydown', 'wheel', 'focus'];
      this.subscriptions.add(merge(...events.map(name => fromEvent(window, name, { passive: true })))
        .pipe(filter(event => event.isTrusted), throttleTime(1000))
        .subscribe(() => this.zone.run(() => this.sendHeartbeat(true))));
    });
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
    this.channel?.close();
  }

  onPageHide(): void {
    if (!this.shuttingDown) this.api.leave(this.clientId);
  }

  onPageShow(event: PageTransitionEvent): void {
    if (event.persisted) this.sendHeartbeat(true);
  }

  private confirmAction(title: string, message: string, allowWait = false): Promise<Choice> {
    this.dialogTitle = title;
    this.dialogMessage = message;
    this.allowWait = allowWait;
    this.previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    this.changes.detectChanges();
    this.confirmation.nativeElement.showModal();
    return new Promise(resolve => this.resolveChoice = resolve);
  }

  choose(choice: Choice): void {
    this.confirmation.nativeElement.close();
    this.previousFocus?.focus();
    if (choice === 'back' && !this.closed && this.state.lifecycle.phase === 'countdown') this.keepOpen();
    this.resolveChoice?.(choice);
    this.resolveChoice = undefined;
  }

  trapTab(event: KeyboardEvent): void {
    if (event.key !== 'Tab') return;
    const buttons = this.confirmation.nativeElement.querySelectorAll('button');
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    if (document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  }

  onThemeChange(event: Event): void {
    this.darkMode = (event.target as HTMLInputElement).checked;
    this.applyTheme();
    const theme = this.darkMode ? 'dark' : 'light';
    try {
      document.cookie = `${THEME_COOKIE}=${theme}; Max-Age=31536000; Path=/; SameSite=Strict`;
      if (this.readThemeCookie() !== theme) {
        this.showNotice('notice.theme_save_error', true);
      }
    } catch (error: unknown) {
      if (!(error instanceof DOMException) || error.name !== 'SecurityError') {
        throw error;
      }
      this.showNotice('notice.theme_save_error', true);
    }
  }

  private applyTheme(): void {
    document.documentElement.dataset['theme'] = this.darkMode ? 'dark' : 'light';
  }

  private readThemeCookie(): string | undefined {
    try {
      return document.cookie
        .split('; ')
        .find((cookie) => cookie.startsWith(`${THEME_COOKIE}=`))
        ?.slice(THEME_COOKIE.length + 1);
    } catch (error: unknown) {
      if (!(error instanceof DOMException) || error.name !== 'SecurityError') {
        throw error;
      }
      this.showNotice('notice.theme_read_error', true);
      return undefined;
    }
  }

  onFileSelection(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.setSelectedFiles(Array.from(input.files ?? []));
  }

  onFolderSelection(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    this.setSelectedFiles(files);
    this.folderSelectionEmpty = files.length === 0;
    if (this.folderSelectionEmpty) {
      this.showNotice('notice.empty_folder');
    }
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.draggingFiles = true;
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.draggingFiles = false;
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.draggingFiles = false;
    this.setSelectedFiles(Array.from(event.dataTransfer?.files ?? []));
  }

  async addFiles(): Promise<void> {
    if (!this.selectedFiles.length || this.uploading) {
      this.showNotice(
        this.skippedFileCount
          ? 'notice.no_compatible_files'
          : this.folderSelectionEmpty
            ? 'notice.folder_no_files'
          : 'notice.select_files',
        true,
      );
      return;
    }
    const files = [...this.selectedFiles];
    const skipped = this.skippedFileCount;
    this.uploading = true;
    this.showNotice('');
    let uploaded = 0;
    const failures: Text[] = [];
    try {
      for (const file of files) {
        try {
          await new Promise<void>((resolve, reject) => {
            this.api.upload(file).subscribe({
              next: (event) => {
                if (event.type === HttpEventType.UploadProgress && event.total) {
                  const percentage = Math.round((event.loaded / event.total) * 100);
                  this.uploadProgress = percentage === 100
                    ? text('upload.validating_file', { file: this.filePath(file) })
                    : text('upload.percentage', { file: this.filePath(file), percentage });
                } else if (event instanceof HttpResponse) {
                  resolve();
                }
              },
              error: (error: unknown) => reject(error),
            });
          });
          uploaded += 1;
        } catch (error: unknown) {
          failures.push(text('upload.failure_detail', { file: this.filePath(file), error: this.errorMessage(error) }));
        }
      }
      this.selectedFiles = [];
      this.skippedFileCount = 0;
      this.skippedFileExamples = [];
      this.folderSelectionEmpty = false;
      if (this.filesInput) {
        this.filesInput.nativeElement.value = '';
      }
      if (this.folderInput) {
        this.folderInput.nativeElement.value = '';
      }
      this.uploadProgress = null;
      const messages = [text('upload.added_count', { count: uploaded })];
      if (skipped) {
        messages.push(text('upload.skipped_count', { count: skipped }));
      }
      if (failures.length) {
        const details = failures.slice(0, 3);
        messages.push(text('upload.failed_count', { count: failures.length }));
        messages.push(...details);
      }
      this.setNotice(messages, failures.length > 0 || uploaded === 0);
      await this.refresh();
    } finally {
      this.uploading = false;
      this.uploadProgress = null;
    }
  }

  get invalidIdleTime(): boolean {
    const minutes = this.settings.idle_minutes;
    return !Number.isInteger(minutes) || minutes < 1 || minutes > 1440;
  }

  restoreIdleTime(): void {
    if (this.invalidIdleTime) this.settings.idle_minutes = this.state.settings.idle_minutes;
  }

  async saveSettings(): Promise<void> {
    if (this.savingSettings) {
      return;
    }
    this.savingSettings = true;
    try {
      const response = await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      this.settings = { ...response.settings };
      this.settingsStatus = 'settings.saved';
      window.setTimeout(() => (this.settingsStatus = ''), 2500);
    } catch (error: unknown) {
      this.setNotice([this.errorMessage(error)], true);
    } finally {
      this.savingSettings = false;
    }
  }

  async startQueue(): Promise<void> {
    try {
      await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      await firstValueFrom(this.api.startQueue());
      this.showNotice('notice.processing_started');
      await this.refresh();
    } catch (error: unknown) {
      this.setNotice([this.errorMessage(error)], true);
    }
  }

  async jobAction(job: TranscriptionJob, action: 'pause' | 'resume' | 'cancel' | 'correct' | 'cancel_correction'): Promise<void> {
    if (action === 'cancel' || action === 'cancel_correction') {
      const title = this.t(action === 'cancel' ? 'action.cancel_job' : 'correction.cancel');
      if (await this.confirmAction(title, this.t('job.confirm_cancel', { name: job.name })) !== 'confirm') return;
    }
    try {
      if (action === 'correct') {
        await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      }
      await firstValueFrom(this.api.jobAction(job.id, action));
      this.showNotice('');
      await this.refresh();
    } catch (error: unknown) {
      this.setNotice([this.errorMessage(error)], true);
    }
  }

  get hasFinishedJobs(): boolean {
    return this.state.jobs.some(job => job.removal_scope === 'finished');
  }

  async removeJob(job: TranscriptionJob): Promise<void> {
    if (await this.confirmAction(this.t('action.remove'), this.t('job.confirm_remove', { name: job.name })) !== 'confirm') return;
    try {
      await firstValueFrom(this.api.removeJob(job.id));
      await this.refresh();
    } catch (error: unknown) {
      this.setNotice([this.errorMessage(error)], true);
    }
  }

  async clearQueue(scope: QueueScope): Promise<void> {
    const title = this.t(scope === 'finished' ? 'queue.clear_finished' : 'queue.clear_pending');
    const message = this.t(scope === 'finished' ? 'queue.confirm_finished' : 'queue.confirm_pending');
    if (await this.confirmAction(title, message) !== 'confirm') return;
    try {
      const result = await firstValueFrom(this.api.clearQueue(scope));
      this.setNotice([text('queue.removed', { count: result.removed })]);
      await this.refresh();
    } catch (error: unknown) {
      this.setNotice([this.errorMessage(error)], true);
    }
  }

  get correctionDownloadBusy(): boolean {
    return this.requestingCorrectionDownload || this.state.model_download.status === 'running';
  }

  get showModelDownload(): boolean {
    return this.state.model_download.status !== 'idle' &&
      (this.state.model_download.model === this.settings.correction_model || this.correctionDownloadBusy);
  }

  correctionModelLabel(model: string | null): string {
    const labels: Record<string, string> = {
      small: 'model.small', medium: 'model.medium', large: 'model.large',
    };
    const key = model ? lookup(labels, model) : 'model.unselected';
    return key ? this.t(key) : model ?? '';
  }

  formatDuration(seconds: number): string {
    const value = Math.max(0, Math.floor(seconds));
    return value < 60 ? `${value} s` : `${Math.floor(value / 60)} min ${value % 60} s`;
  }

  correctionStatusLabel(job: TranscriptionJob): string {
    if (job.correction_status === 'done' && job.correction_has_rejected_changes) return this.t('correction.warnings');
    const labels: Record<string, string> = {
      queued: 'correction.queued', running: 'correction.running', cancelling: 'correction.cancelling',
      done: 'correction.done', cancelled: 'correction.cancelled', error: 'correction.error',
    };
    const key = lookup(labels, job.correction_status);
    return key ? this.t(key) : job.correction_status;
  }

  jobStatusLabel(status: string): string {
    const labels: Record<string, string> = {
      queued: 'job.queued', running: 'job.running', paused: 'job.paused',
      cancelling: 'job.cancelling', cancelled: 'job.cancelled', done: 'job.done', error: 'job.error',
    };
    const key = lookup(labels, status);
    return key ? this.t(key) : status;
  }

  downloadPhaseLabel(phase: string): string {
    const labels: Record<string, string> = {
      preparing: 'download.preparing', downloading: 'download.downloading',
      verifying: 'download.verifying', done: 'download.done', error: 'download.error',
    };
    const key = lookup(labels, phase);
    return key ? this.t(key) : phase;
  }

  trackJob(_index: number, job: TranscriptionJob): string {
    return job.id;
  }

  async downloadCorrectionModel(): Promise<void> {
    if (this.correctionDownloadBusy || this.shuttingDown || this.removingModel) return;
    const model = this.settings.correction_model;
    const info = this.state.correction_models[model];
    if (!info || info.installed) return;
    this.requestingCorrectionDownload = true;
    this.correctionModelRequestError = null;
    try {
      await firstValueFrom(this.api.installCorrectionModel(model));
      await this.refresh();
    } catch (error: unknown) {
      this.correctionModelRequestError = this.errorMessage(error);
    } finally {
      this.requestingCorrectionDownload = false;
    }
  }

  get modelRemovalBlocked(): boolean {
    return !!this.removingModel || this.correctionDownloadBusy || this.shuttingDown ||
      this.connectionState !== 'connected' || this.state.active_id !== null ||
      this.state.jobs.some((job) =>
        ['queued', 'running', 'paused', 'cancelling'].includes(job.status) ||
        ['queued', 'running', 'cancelling'].includes(job.correction_status));
  }

  async uninstallModel(kind: 'whisper' | 'correction'): Promise<void> {
    if (this.modelRemovalBlocked) return;
    const model = kind === 'whisper' ? this.settings.model : this.settings.correction_model;
    const modelKeys: Record<string, string> = { small: 'model.small', medium: 'model.medium', large: 'model.large' };
    const modelKey = lookup(modelKeys, model);
    const label = kind === 'whisper' ? text('model.whisper_label', { model }) :
      text('model.correction_label', { model: modelKey ? text(modelKey) : raw(model) });
    if (await this.confirmAction(this.t('model.uninstall'),
      `${this.t('model.confirm_uninstall', { model: this.render(label) })} ` +
      this.t(kind === 'whisper'
        ? 'model.whisper_redownload'
        : 'model.correction_redownload'),
    ) !== 'confirm') return;
    this.removingModel = kind;
    this.modelRemovalStatus[kind] = text('model.removing_label', { model: label });
    this.modelRemovalError[kind] = false;
    try {
      await firstValueFrom(this.api.uninstallModel(kind, model));
      this.modelRemovalStatus[kind] = text('model.removed_label', { model: label });
      await this.refresh();
    } catch (error: unknown) {
      this.modelRemovalStatus[kind] = this.errorMessage(error);
      this.modelRemovalError[kind] = true;
    } finally {
      this.removingModel = null;
    }
  }

  canCorrect(job: TranscriptionJob): boolean {
    return job.status === 'done' && this.state.active_id !== job.id && !!job.output_name &&
      /\.(txt|docx|odt)$/i.test(job.output_name) &&
      !['queued', 'running', 'cancelling'].includes(job.correction_status);
  }

  async closeApplication(): Promise<void> {
    if (this.shuttingDown) return;
    const busy = this.state.lifecycle.busy || this.uploading || this.correctionDownloadBusy;
    const choice = await this.confirmAction(this.t('app.close'),
      this.t(busy ? 'app.confirm_busy' : 'app.confirm_close'), busy);
    if (choice === 'back') return;
    this.shuttingDown = choice !== 'wait';
    if (this.shuttingDown) this.showNotice('app.closing');
    try {
      const result = await firstValueFrom(this.api.shutdown(choice === 'wait' ? 'wait' : busy ? 'cancel' : 'idle'));
      if (result.shutting_down) {
        this.channel?.postMessage('closed');
        this.showClosed();
      } else {
        await this.refresh();
      }
    } catch (error: unknown) {
      this.shuttingDown = false;
      this.setNotice([this.errorMessage(error)], true);
    }
  }

  private showClosed(): void {
    this.closed = this.shuttingDown = true;
    if (this.confirmation.nativeElement.open) this.choose('back');
    this.subscriptions.unsubscribe();
    this.channel?.close();
  }

  get activeJob(): TranscriptionJob | undefined {
    return this.state.jobs.find((job) => job.id === this.state.active_id);
  }

  get queuedCount(): number {
    return this.state.jobs.filter((job) => ACTIVE_STATUSES.has(job.status)).length;
  }

  get hasQueuedJobs(): boolean {
    return this.state.jobs.some((job) => job.status === 'queued');
  }

  private async refresh(): Promise<void> {
    if (this.refreshing || this.shuttingDown) {
      return;
    }
    this.refreshing = true;
    try {
      this.state = await firstValueFrom(this.api.getState());
      const lifecycle = this.state.lifecycle;
      if (lifecycle?.phase === 'closing') {
        this.showClosed();
        return;
      }
      this.countdownEnd = lifecycle?.phase === 'countdown' ? Date.now() + (lifecycle.remaining_seconds ?? 0) * 1000 : undefined;
      this.connectionState = 'connected';
      if (this.connectionErrorMessage && this.notice[0] === this.connectionErrorMessage) {
        this.showNotice('');
      }
      this.connectionErrorMessage = null;
      if (!this.initialized) {
        this.settings = { ...this.state.settings };
        this.initialized = true;
      }
    } catch (error: unknown) {
      if (this.countdownEnd && Date.now() >= this.countdownEnd && error instanceof HttpErrorResponse && !error.status) {
        this.showClosed();
        return;
      }
      this.connectionState = 'disconnected';
      this.connectionErrorMessage = this.errorMessage(error);
      this.setNotice([this.connectionErrorMessage], true);
    } finally {
      this.refreshing = false;
    }
  }

  keepOpen(): void {
    this.sendHeartbeat(true, true);
  }

  private sendHeartbeat(active = false, keepOpen = false): void {
    if (this.shuttingDown) {
      return;
    }
    this.api.heartbeat(this.clientId, active, keepOpen).subscribe({
      next: () => {
        if (active && this.state.lifecycle.phase !== 'running') void this.refresh();
      },
      error: (error: unknown) => {
        this.connectionErrorMessage = this.errorMessage(error);
        this.setNotice([this.connectionErrorMessage], true);
      },
    });
  }

  private showNotice(key: string, isError = false): void {
    this.setNotice(key ? [text(key)] : [], isError);
  }

  private setNotice(messages: Text[], isError = false): void {
    this.notice = messages;
    this.noticeIsError = isError;
  }

  private setSelectedFiles(files: File[]): void {
    this.folderSelectionEmpty = false;
    this.selectedFiles = files.filter((file) => this.isSupportedMedia(file));
    const skipped = files.filter((file) => !this.isSupportedMedia(file));
    this.skippedFileCount = skipped.length;
    this.skippedFileExamples = skipped.slice(0, 3).map((file) => this.filePath(file));
    if (skipped.length) {
      this.setNotice([text('media.skipped_notice', {
        count: skipped.length, examples: this.skippedFileExamples.join(', '),
      })], true);
    } else {
      this.showNotice('');
    }
  }

  private isSupportedMedia(file: File): boolean {
    const extension = file.name.split('.').pop()?.toLowerCase();
    return !!extension && MEDIA_EXTENSIONS.has(extension);
  }

  private filePath(file: File): string {
    return file.webkitRelativePath || file.name;
  }

  private errorMessage(error: unknown): Text {
    if (error instanceof HttpErrorResponse) {
      const payload = error.error;
      if (payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string') {
        return raw(payload.error);
      }
    }
    if (error instanceof Error) {
      return raw(error.message);
    }
    return text('error.unexpected');
  }
}
