const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('../frontend/node_modules/typescript');

const app = path.join(__dirname, '../frontend/src/app');
const storage = new Map();
const document = { documentElement: { lang: '', dataset: {} }, createElement: () => ({}) };
const cookies = new Map();
let cookiesBlocked = false;
let lastCookie = '';
Object.defineProperty(document, 'cookie', {
  get() {
    if (cookiesBlocked) throw new Error('cookies blocked');
    return [...cookies].map(([key, value]) => `${key}=${value}`).join('; ');
  },
  set(value) {
    if (cookiesBlocked) throw new Error('cookies blocked');
    lastCookie = value;
    const [key, cookieValue] = value.split(';', 1)[0].split('=');
    cookies.set(key, cookieValue);
  },
});
const localStorage = {
  getItem: key => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
};
const sessionStorage = { getItem: () => null, setItem: () => {} };
const core = {
  Injectable: () => value => value,
  Component: () => value => value,
  ViewChild: () => () => {},
  inject: () => undefined,
};

function load(file, imports) {
  const source = fs.readFileSync(path.join(app, file + '.ts'), 'utf8');
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, experimentalDecorators: true },
  }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(js, {
    module, exports: module.exports,
    require: name => {
      if (!(name in imports)) throw new Error(`Unexpected import: ${name}`);
      return imports[name];
    },
    document, localStorage, sessionStorage, crypto: { randomUUID: () => '0123456789abcdef0123456789abcdef' },
    window: {}, Set, Object, Array, Math, Error,
  }, { filename: file });
  return module.exports;
}

const ES = load('locale.es', {}).ES;
const EN = load('locale.en', {}).EN;
const { Translations } = load('translations', {
  '@angular/core': core, './locale.es': { ES }, './locale.en': { EN: { ...EN, 'settings.saved': undefined } },
});
const translations = new Translations();
assert.equal(translations.language, 'es');
assert.equal(translations.t('job.progress', { name: 'clip.wav' }), ES['job.progress'].replace('{name}', 'clip.wav'));
assert.equal(translations.t('job.progress'), ES['job.progress']);
assert.equal(translations.t('missing.key'), 'missing.key');
assert.equal(translations.t('constructor'), 'constructor');
translations.setLanguage('en');
assert.equal(translations.t('settings.saved'), ES['settings.saved']);
assert.equal(document.documentElement.lang, 'en');
assert.equal(lastCookie, 'transcriptor-ui-language=en; Max-Age=31536000; Path=/; SameSite=Strict');
storage.clear();
assert.equal(new Translations().language, 'en');
translations.setLanguage('invalid');
assert.equal(translations.language, 'en');
translations.setLanguage('es');
assert.equal(new Translations().language, 'es');
cookies.set('transcriptor-ui-language', 'invalid');
assert.equal(new Translations().language, 'es');
cookiesBlocked = true;
assert.equal(new Translations().language, 'es');
translations.setLanguage('en');
assert.equal(translations.language, 'en');
cookiesBlocked = false;

class HttpErrorResponse {}
core.inject = token => token === Translations ? translations : {};
const { AppComponent } = load('app.component', {
  '@angular/core': core,
  '@angular/common/http': { HttpErrorResponse, HttpEventType: {}, HttpResponse: class {} },
  '@angular/common': { CommonModule: {} },
  '@angular/forms': { FormsModule: {} },
  rxjs: { firstValueFrom: value => value },
  './info-tip.component': { InfoTipComponent: class {} },
  './translations': { Translations },
  './transcription-api.service': { TranscriptionApiService: class {} },
});
const component = new AppComponent();
component.onFolderSelection({ target: { files: [] } });
assert.equal(component.render(component.notice[0]), EN['notice.empty_folder']);
translations.setLanguage('es');
assert.equal(component.render(component.notice[0]), ES['notice.empty_folder']);
component.onFileSelection({ target: { files: [{ name: 'bad.xyz', webkitRelativePath: '' }] } });
assert.match(component.render(component.notice[0]), /bad\.xyz/);
translations.setLanguage('en');
assert.equal(component.render(component.notice[0]), EN['media.skipped_notice'].replace('{count}', '1').replace('{examples}', 'bad.xyz'));
assert.equal(component.jobStatusLabel('running'), EN['job.running']);
assert.equal(component.jobStatusLabel('future-status'), 'future-status');
assert.equal(component.jobStatusLabel('toString'), 'toString');
assert.equal(component.downloadPhaseLabel('future-phase'), 'future-phase');
assert.equal(component.correctionStatusLabel({ correction_status: 'done', correction_has_rejected_changes: true }), EN['correction.warnings']);
const diagnostic = 'segment 2/9; rejected: 3';
assert.equal(component.render(component.errorMessage(new Error(diagnostic))), diagnostic);
translations.setLanguage('es');
assert.equal(component.render(component.errorMessage(new Error(diagnostic))), diagnostic);

async function checkConnectionRecovery() {
  const error = new Error('connection failed');
  const state = { settings: {} };
  component.api = {
    getState: () => Promise.reject(error),
    heartbeat: () => ({ subscribe: ({ error: onError }) => onError(error) }),
  };
  await component.refresh();
  component.sendHeartbeat();
  assert.equal(component.notice.length, 1);
  component.api.getState = () => Promise.resolve(state);
  await component.refresh();
  assert.equal(component.connectionState, 'connected');
  assert.equal(component.notice.length, 0);

  component.sendHeartbeat();
  component.showNotice('notice.processing_started');
  await component.refresh();
  assert.equal(component.notice.length, 1);
  assert.equal(component.render(component.notice[0]), ES['notice.processing_started']);
}

checkConnectionRecovery().then(() => console.log('Frontend translation runtime checks passed')).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
