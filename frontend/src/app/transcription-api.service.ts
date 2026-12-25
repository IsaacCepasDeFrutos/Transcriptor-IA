import { HttpClient, HttpEvent, HttpHeaders } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export interface TranscriptionSettings {
  preset: string;
  model: string;
  format: string;
  style: string;
  language: string;
  temperature: number;
  beam_size: number;
  segment_videos: boolean;
  auto_correct: boolean;
  correction_model: string;
  idle_enabled: boolean;
  idle_minutes: number;
}

export type QueueScope = 'finished' | 'pending';

export interface TranscriptionJob {
  id: string;
  removal_scope: QueueScope | null;
  name: string;
  status: string;
  progress: number;
  message: string;
  message_is_detail?: boolean;
  eta: number | null;
  output_name: string | null;
  error: string | null;
  logs: string[];
  correction_status: string;
  correction_progress: number;
  correction_eta: number | null;
  correction_error: string | null;
  correction_message: string;
  correction_message_is_detail?: boolean;
  correction_model: string | null;
  correction_logs: string[];
  correction_elapsed_seconds: number;
  correction_has_rejected_changes: boolean;
  corrected_output_name: string | null;
}

export interface ModelDownload {
  status: 'idle' | 'running' | 'done' | 'error';
  phase: 'idle' | 'preparing' | 'downloading' | 'verifying' | 'done' | 'error';
  model: string | null;
  error: string | null;
  message: string;
  completed_files: number;
  total_files: number | null;
  elapsed_seconds: number;
  inactive_seconds: number;
  logs: string[];
}

export interface AppState {
  jobs: TranscriptionJob[];
  settings: TranscriptionSettings;
  active_id: string | null;
  warnings?: string[];
  whisper_models: Record<string, { installed: boolean }>;
  correction_models: Record<string, { installed: boolean; removable: boolean; size_gb: number }>;
  model_download: ModelDownload;
  lifecycle: {
    phase: 'running' | 'pending' | 'countdown' | 'closing';
    reason: 'idle' | 'manual' | 'no_clients' | null;
    busy: boolean;
    remaining_seconds: number | null;
  };
}

export interface UploadResponse {
  id: string;
}

export interface SettingsResponse {
  settings: TranscriptionSettings;
}

@Injectable({ providedIn: 'root' })
export class TranscriptionApiService {
  private readonly http = inject(HttpClient);
  private readonly token =
    document.querySelector<HTMLMetaElement>('meta[name="transcriptor-token"]')?.content ?? '';
  private readonly headers = new HttpHeaders({ 'X-Transcriptor-Token': this.token });

  getState(): Observable<AppState> {
    return this.http.get<AppState>('/api/state', { headers: this.headers });
  }

  upload(file: File): Observable<HttpEvent<UploadResponse>> {
    const relativePath = file.webkitRelativePath || file.name;
    return this.http.post<UploadResponse>('/api/files', file, {
      headers: this.headers
        .set('X-Filename', encodeURIComponent(file.name))
        .set('X-Relative-Path', encodeURIComponent(relativePath)),
      observe: 'events',
      reportProgress: true,
    });
  }

  saveSettings(settings: TranscriptionSettings): Observable<SettingsResponse> {
    return this.http.put<SettingsResponse>('/api/settings', settings, { headers: this.headers });
  }

  startQueue(): Observable<{ started: boolean }> {
    return this.http.post<{ started: boolean }>('/api/start', {}, { headers: this.headers });
  }

  jobAction(id: string, action: 'pause' | 'resume' | 'cancel' | 'correct' | 'cancel_correction'): Observable<{ updated: boolean }> {
    return this.http.post<{ updated: boolean }>(
      `/api/jobs/${encodeURIComponent(id)}/${action}`,
      {},
      { headers: this.headers },
    );
  }

  installCorrectionModel(model: string): Observable<{ started: boolean }> {
    return this.http.post<{ started: boolean }>(
      '/api/correction-models/install', { model }, { headers: this.headers },
    );
  }

  uninstallModel(kind: 'whisper' | 'correction', model: string): Observable<{ removed: boolean }> {
    return this.http.post<{ removed: boolean }>(
      '/api/models/uninstall', { kind, model }, { headers: this.headers },
    );
  }

  removeJob(id: string): Observable<{ removed: boolean }> {
    return this.http.delete<{ removed: boolean }>(`/api/jobs/${encodeURIComponent(id)}`, { headers: this.headers });
  }

  clearQueue(scope: QueueScope): Observable<{ removed: number }> {
    return this.http.post<{ removed: number }>('/api/queue/clear', { scope }, { headers: this.headers });
  }

  shutdown(mode: 'idle' | 'wait' | 'cancel'): Observable<{ shutting_down: boolean }> {
    return this.http.post<{ shutting_down: boolean }>('/api/shutdown', { mode }, { headers: this.headers });
  }

  heartbeat(clientId: string, active: boolean, keepOpen: boolean): Observable<{ alive: boolean }> {
    return this.http.post<{ alive: boolean }>(
      '/api/lifecycle/heartbeat',
      { client_id: clientId, active, keep_open: keepOpen },
      { headers: this.headers },
    );
  }

  leave(clientId: string): void {
    const body = JSON.stringify({ client_id: clientId, token: this.token });
    if (navigator.sendBeacon('/api/lifecycle/leave', new Blob([body], { type: 'application/json' }))) return;
    void fetch('/api/lifecycle/leave', {
      method: 'POST', keepalive: true,
      headers: { 'Content-Type': 'application/json', 'X-Transcriptor-Token': this.token },
      body,
    }).then(response => {
      if (!response.ok) console.warn('pagehide', response.status);
    }).catch(error => console.warn('pagehide', error));
  }
}
