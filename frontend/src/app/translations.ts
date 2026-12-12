import { Injectable } from '@angular/core';
import { ES } from './locale.es';
import { EN } from './locale.en';

export type UiLanguage = 'es' | 'en';
export type TranslationParams = Record<string, string | number>;
const LANGUAGE_KEY = 'transcriptor-ui-language';

@Injectable({ providedIn: 'root' })
export class Translations {
  language: UiLanguage = 'es';

  constructor() {
    try {
      if (localStorage.getItem(LANGUAGE_KEY) === 'en') this.language = 'en';
    } catch {
      // The interface remains usable when browser storage is unavailable.
    }
    this.updateDocumentLanguage();
  }

  setLanguage(language: string): void {
    if (language !== 'es' && language !== 'en') return;
    this.language = language;
    this.updateDocumentLanguage();
    try {
      localStorage.setItem(LANGUAGE_KEY, language);
    } catch {
      // The selection still applies for this session.
    }
  }

  t(key: string, params: TranslationParams = {}): string {
    const locale: Readonly<Record<string, string>> = this.language === 'en' ? EN : ES;
    const fallback: Readonly<Record<string, string>> = ES;
    const lookup = (catalog: Readonly<Record<string, string>>): string | undefined =>
      Object.prototype.hasOwnProperty.call(catalog, key) ? catalog[key] : undefined;
    return (lookup(locale) ?? lookup(fallback) ?? key).replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g,
      (match, name: string) => Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match);
  }

  private updateDocumentLanguage(): void {
    document.documentElement.lang = this.language;
  }
}
