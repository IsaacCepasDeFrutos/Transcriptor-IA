import { HttpEventType, HttpResponse } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnDestroy, OnInit, ViewChild, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, firstValueFrom, interval } from 'rxjs';
import { InfoTipComponent } from './info-tip.component';
import {
  AppState,
  TranscriptionApiService,
  TranscriptionJob,
  TranscriptionSettings,
} from './transcription-api.service';

const DEFAULT_SETTINGS: TranscriptionSettings = {
  model: 'small',
  format: 'TXT',
  style: 'PLAIN',
  language: 'auto',
  temperature: 0,
  beam_size: 5,
  fast_mode: false,
  segment_videos: false,
};

const ACTIVE_STATUSES = new Set(['queued', 'running', 'paused', 'cancelling']);
const CLIENT_HEARTBEAT_MS = 15_000;
const CLIENT_ID_KEY = 'transcriptor-client-id';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule, InfoTipComponent],
  templateUrl: './app.component.html',
})
export class AppComponent implements OnInit, OnDestroy {
  private readonly api = inject(TranscriptionApiService);
  private pollSubscription?: Subscription;
  private heartbeatSubscription?: Subscription;
  private refreshing = false;
  private initialized = false;
  private readonly clientId = this.getClientId();
  @ViewChild('filesInput') private filesInput?: ElementRef<HTMLInputElement>;

  state: AppState = { jobs: [], settings: DEFAULT_SETTINGS, active_id: null };
  settings: TranscriptionSettings = { ...DEFAULT_SETTINGS };
  selectedFiles: File[] = [];
  notice = '';
  noticeIsError = false;
  settingsStatus = '';
  uploadProgress = '';
  uploading = false;
  savingSettings = false;
  shuttingDown = false;
  draggingFiles = false;

  ngOnInit(): void {
    void this.refresh();
    this.pollSubscription = interval(1000).subscribe(() => void this.refresh());
    this.sendHeartbeat();
    this.heartbeatSubscription = interval(CLIENT_HEARTBEAT_MS).subscribe(() => this.sendHeartbeat());
  }

  ngOnDestroy(): void {
    this.pollSubscription?.unsubscribe();
    this.heartbeatSubscription?.unsubscribe();
  }

  onFileSelection(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.selectedFiles = Array.from(input.files ?? []);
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
    this.selectedFiles = Array.from(event.dataTransfer?.files ?? []);
  }

  async addFiles(): Promise<void> {
    if (!this.selectedFiles.length || this.uploading) {
      this.showNotice('Selecciona al menos un archivo multimedia.', true);
      return;
    }
    this.uploading = true;
    this.showNotice('');
    try {
      for (const file of this.selectedFiles) {
        await new Promise<void>((resolve, reject) => {
          this.api.upload(file).subscribe({
            next: (event) => {
              if (event.type === HttpEventType.UploadProgress && event.total) {
                this.uploadProgress = `${file.name}: ${Math.round((event.loaded / event.total) * 100)}%`;
              } else if (event instanceof HttpResponse) {
                resolve();
              }
            },
            error: (error: unknown) => reject(error),
          });
        });
      }
      this.selectedFiles = [];
      if (this.filesInput) {
        this.filesInput.nativeElement.value = '';
      }
      this.uploadProgress = '';
      this.showNotice('Archivos añadidos a la cola.');
      await this.refresh();
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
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

  async jobAction(job: TranscriptionJob, action: 'pause' | 'resume' | 'cancel'): Promise<void> {
    try {
      await firstValueFrom(this.api.jobAction(job.id, action));
      this.showNotice('');
      await this.refresh();
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
    }
  }

  async closeApplication(): Promise<void> {
    if (this.shuttingDown || !window.confirm(
      '¿Cerrar Transcriptor IA? El trabajo activo se cancelará; las transcripciones completadas se conservarán.',
    )) {
      return;
    }
    this.shuttingDown = true;
    this.showNotice('Cerrando el servicio local y limpiando cargas temporales…');
    try {
      await firstValueFrom(this.api.shutdown());
      this.pollSubscription?.unsubscribe();
      this.heartbeatSubscription?.unsubscribe();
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
      if (!this.initialized) {
        this.settings = { ...this.state.settings };
        this.initialized = true;
      }
    } catch (error: unknown) {
      this.showNotice(this.errorMessage(error), true);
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

  private errorMessage(error: unknown): string {
    if (error instanceof Error) {
      return error.message;
    }
    return 'Se produjo un error inesperado en la interfaz local.';
  }
}
