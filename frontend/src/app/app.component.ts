import { HttpErrorResponse, HttpEventType, HttpResponse } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnDestroy, OnInit, ViewChild, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, firstValueFrom, interval } from 'rxjs';
import { InfoTipComponent } from './info-tip.component';
import { Translations } from './translations';
import {
  AppState,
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
};

const ACTIVE_STATUSES = new Set(['queued', 'running', 'paused', 'cancelling']);
const CLIENT_HEARTBEAT_MS = 15_000;
const CLIENT_ID_KEY = 'transcriptor-client-id';
const THEME_COOKIE = 'transcriptor-ui-theme';
const MEDIA_EXTENSIONS = new Set([
  'wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'opus', 'wma', 'aiff', 'aif', 'amr', 'ac3',
  'mka', 'mpa', 'mp2', 'caf', 'mp4', 'm4v', 'mov', 'mkv', 'avi', 'wmv', 'flv', 'webm',
  'mpeg', 'mpg', '3gp', '3g2', 'ts', 'm2ts', 'mts',
]);

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule, InfoTipComponent],
  templateUrl: './app.component.html',
})
export class AppComponent implements OnInit, OnDestroy {
  readonly translations = inject(Translations);
  readonly t = (text: string): string => this.translations.t(text);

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
  private pollSubscription?: Subscription;
  private heartbeatSubscription?: Subscription;
  private refreshing = false;
  private initialized = false;
  private connectionErrorMessage = '';
  private readonly clientId = this.getClientId();
  @ViewChild('filesInput') private filesInput?: ElementRef<HTMLInputElement>;
  @ViewChild('folderInput') private folderInput?: ElementRef<HTMLInputElement>;

  state: AppState = {
    jobs: [], settings: DEFAULT_SETTINGS, active_id: null,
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
  notice = '';
  noticeIsError = false;
  settingsStatus = '';
  uploadProgress = '';
  uploading = false;
  savingSettings = false;
  requestingCorrectionDownload = false;
  correctionModelRequestError = '';
  removingModel: 'whisper' | 'correction' | null = null;
  modelRemovalStatus = { whisper: '', correction: '' };
  modelRemovalError = { whisper: false, correction: false };
  shuttingDown = false;
  draggingFiles = false;
  darkMode = false;
  connectionState: 'connecting' | 'connected' | 'disconnected' = 'connecting';

  ngOnInit(): void {
    this.darkMode = this.readThemeCookie() === 'dark';
    this.applyTheme();
    void this.refresh();
    this.pollSubscription = interval(1000).subscribe(() => void this.refresh());
    this.sendHeartbeat();
    this.heartbeatSubscription = interval(CLIENT_HEARTBEAT_MS).subscribe(() => this.sendHeartbeat());
  }

  ngOnDestroy(): void {
    this.pollSubscription?.unsubscribe();
    this.heartbeatSubscription?.unsubscribe();
  }

  onThemeChange(event: Event): void {
    this.darkMode = (event.target as HTMLInputElement).checked;
    this.applyTheme();
    const theme = this.darkMode ? 'dark' : 'light';
    try {
      document.cookie = `${THEME_COOKIE}=${theme}; Max-Age=31536000; Path=/; SameSite=Strict`;
      if (this.readThemeCookie() !== theme) {
        this.showNotice('No se pudo guardar la preferencia de apariencia en este navegador.', true);
      }
    } catch (error: unknown) {
      if (!(error instanceof DOMException) || error.name !== 'SecurityError') {
        throw error;
      }
      this.showNotice('No se pudo guardar la preferencia de apariencia en este navegador.', true);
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
      this.showNotice('No se pudo leer la preferencia de apariencia en este navegador.', true);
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
      this.showNotice('No se encontraron archivos en la carpeta seleccionada; puede estar vacía o no contener medios compatibles.');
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
          ? 'No se encontró ningún archivo multimedia compatible en la selección.'
          : this.folderSelectionEmpty
            ? 'La carpeta seleccionada no contiene archivos para añadir.'
          : 'Selecciona al menos un archivo multimedia.',
        true,
      );
      return;
    }
    const files = [...this.selectedFiles];
    const skipped = this.skippedFileCount;
    this.uploading = true;
    this.showNotice('');
    let uploaded = 0;
    const failures: string[] = [];
    try {
      for (const file of files) {
        try {
          await new Promise<void>((resolve, reject) => {
            this.api.upload(file).subscribe({
              next: (event) => {
                if (event.type === HttpEventType.UploadProgress && event.total) {
                  const percentage = Math.round((event.loaded / event.total) * 100);
                  this.uploadProgress = percentage === 100
                    ? `${this.filePath(file)}: ${this.t('validando audio/vídeo…')}`
                    : `${this.filePath(file)}: ${percentage}%`;
                } else if (event instanceof HttpResponse) {
                  resolve();
                }
              },
              error: (error: unknown) => reject(error),
            });
          });
          uploaded += 1;
        } catch (error: unknown) {
          failures.push(`${this.filePath(file)}: ${this.errorMessage(error)}`);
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
      this.uploadProgress = '';
      const messages = [`${uploaded} ${this.t('archivo(s) añadido(s) a la cola.')}`];
      if (skipped) {
        messages.push(`${skipped} ${this.t('archivo(s) incompatible(s) omitido(s).')}`);
      }
      if (failures.length) {
        messages.push(`${this.t('No se pudieron añadir')} ${failures.length}: ${failures.slice(0, 3).join('; ')}`);
      }
      this.showNotice(messages.join(' '), failures.length > 0 || uploaded === 0);
      await this.refresh();
    } finally {
      this.uploading = false;
      this.uploadProgress = '';
    }
  }

  async saveSettings(): Promise<void> {
    if (this.savingSettings) {
      return;
    }
    this.savingSettings = true;
    try {
      const response = await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      this.settings = { ...response.settings };
      this.settingsStatus = 'Configuración guardada';
      window.setTimeout(() => (this.settingsStatus = ''), 2500);
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
    } finally {
      this.savingSettings = false;
    }
  }

  async startQueue(): Promise<void> {
    try {
      await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      await firstValueFrom(this.api.startQueue());
      this.showNotice('Procesamiento iniciado.');
      await this.refresh();
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
    }
  }

  async jobAction(job: TranscriptionJob, action: 'pause' | 'resume' | 'cancel' | 'correct' | 'cancel_correction'): Promise<void> {
    try {
      if (action === 'correct') {
        await firstValueFrom(this.api.saveSettings({ ...this.settings }));
      }
      await firstValueFrom(this.api.jobAction(job.id, action));
      this.showNotice('');
      await this.refresh();
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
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
      small: 'Pequeño · 0,5B', medium: 'Mediano · 1,5B', large: 'Grande · 7B',
    };
    return this.t(model ? labels[model] ?? model : 'Sin seleccionar');
  }

  formatDuration(seconds: number): string {
    const value = Math.max(0, Math.floor(seconds));
    return value < 60 ? `${value} s` : `${Math.floor(value / 60)} min ${value % 60} s`;
  }

  correctionStatusLabel(job: TranscriptionJob): string {
    if (job.correction_status === 'done' && job.correction_has_rejected_changes) return this.t('Terminada con avisos');
    const labels: Record<string, string> = {
      queued: 'En espera', running: 'Corrigiendo', cancelling: 'Cancelando',
      done: 'Corrección terminada', cancelled: 'Corrección cancelada', error: 'Error de corrección',
    };
    return this.t(labels[job.correction_status] ?? job.correction_status);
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
    this.correctionModelRequestError = '';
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
    const label = kind === 'whisper' ? `Whisper ${model}` : `${this.t('Corrección')} ${this.correctionModelLabel(model)}`;
    if (!window.confirm(
      `${this.t('¿Desinstalar')} ${label}? ${this.t('Se borrarán sus archivos locales, no tus transcripciones.')} ` +
      this.t(kind === 'whisper'
        ? 'Se descargará de nuevo al transcribir con este modelo. La caché puede estar compartida con otras aplicaciones.'
        : 'Tendrás que descargarlo de nuevo antes de corregir.'),
    )) return;
    this.removingModel = kind;
    this.modelRemovalStatus[kind] = `${this.t('Desinstalando')} ${label}…`;
    this.modelRemovalError[kind] = false;
    try {
      await firstValueFrom(this.api.uninstallModel(kind, model));
      this.modelRemovalStatus[kind] = `${label} ${this.t('desinstalado. Tus transcripciones se conservan.')}`;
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
    if (this.shuttingDown || !window.confirm(
      this.t('¿Cerrar Transcriptor IA? El trabajo activo se cancelará; las transcripciones completadas se conservarán.'),
    )) {
      return;
    }
    this.shuttingDown = true;
    this.showNotice('Cerrando el servicio local y limpiando cargas temporales…');
    try {
      await firstValueFrom(this.api.shutdown());
      this.pollSubscription?.unsubscribe();
      this.heartbeatSubscription?.unsubscribe();
      this.connectionState = 'disconnected';
      this.showNotice('Cierre solicitado. Se conservarán las transcripciones completadas; puedes cerrar esta pestaña.');
    } catch (error: unknown) {
      this.shuttingDown = false;
      this.showNotice(this.errorMessage(error), true);
    }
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

  isActive(job: TranscriptionJob): boolean {
    return ACTIVE_STATUSES.has(job.status);
  }

  private async refresh(): Promise<void> {
    if (this.refreshing || this.shuttingDown) {
      return;
    }
    this.refreshing = true;
    try {
      this.state = await firstValueFrom(this.api.getState());
      this.connectionState = 'connected';
      if (this.connectionErrorMessage && this.notice === this.connectionErrorMessage) {
        this.showNotice('');
      }
      this.connectionErrorMessage = '';
      if (!this.initialized) {
        this.settings = { ...this.state.settings };
        this.initialized = true;
      }
    } catch (error: unknown) {
      this.connectionState = 'disconnected';
      this.connectionErrorMessage = this.errorMessage(error);
      this.showNotice(this.connectionErrorMessage, true);
    } finally {
      this.refreshing = false;
    }
  }

  private getClientId(): string {
    const storedId = sessionStorage.getItem(CLIENT_ID_KEY);
    if (storedId && /^[A-Za-z0-9_-]{16,128}$/.test(storedId)) {
      return storedId;
    }
    const clientId = crypto.randomUUID().replace(/-/g, '');
    sessionStorage.setItem(CLIENT_ID_KEY, clientId);
    return clientId;
  }

  private sendHeartbeat(): void {
    if (this.shuttingDown) {
      return;
    }
    this.api.heartbeat(this.clientId).subscribe({
      error: (error: unknown) => this.showNotice(this.errorMessage(error), true),
    });
  }

  private showNotice(message: string, isError = false): void {
    this.notice = message;
    this.noticeIsError = isError;
  }

  private setSelectedFiles(files: File[]): void {
    this.folderSelectionEmpty = false;
    this.selectedFiles = files.filter((file) => this.isSupportedMedia(file));
    const skipped = files.filter((file) => !this.isSupportedMedia(file));
    this.skippedFileCount = skipped.length;
    this.skippedFileExamples = skipped.slice(0, 3).map((file) => this.filePath(file));
    if (skipped.length) {
      this.showNotice(
        `${skipped.length} ${this.t('incompatible(s) omitido(s)')}${this.skippedFileExamples.length
          ? `: ${this.skippedFileExamples.join(', ')}`
          : ''}.`,
        true,
      );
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

  private errorMessage(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const payload = error.error;
      if (payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string') {
        return payload.error;
      }
    }
    if (error instanceof Error) {
      return error.message;
    }
    return this.t('Se produjo un error inesperado en la interfaz local.');
  }
}
