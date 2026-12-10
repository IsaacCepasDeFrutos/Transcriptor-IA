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
}

export interface TranscriptionJob {
  id: string;
  name: string;
  status: string;
  progress: number;
  message: string;
  eta: number | null;
  output_name: string | null;
  error: string | null;
  logs: string[];
  correction_status: string;
  correction_progress: number;
  correction_eta: number | null;
  correction_error: string | null;
  correction_message: string;
  corrected_output_name: string | null;
}

export interface AppState {
  jobs: TranscriptionJob[];
  settings: TranscriptionSettings;
  active_id: string | null;
  warnings?: string[];
  correction_models: Record<string, { installed: boolean; size_gb: number }>;
  model_download: { status: string; model: string | null; error: string | null };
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

  shutdown(): Observable<{ shutting_down: boolean }> {
    return this.http.post<{ shutting_down: boolean }>('/api/shutdown', {}, { headers: this.headers });
  }

  heartbeat(clientId: string): Observable<{ alive: boolean }> {
    return this.http.post<{ alive: boolean }>(
      '/api/lifecycle/heartbeat',
      { client_id: clientId },
      { headers: this.headers },
    );
  }
}
