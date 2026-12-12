import { Injectable } from '@angular/core';

const ENGLISH: Record<string, string> = {
  'Navegación principal': 'Main navigation',
  'TU ESPACIO LOCAL': 'YOUR LOCAL WORKSPACE',
  'Secciones': 'Sections',
  'Transcribir': 'Transcribe',
  'Cola de trabajos': 'Job queue',
  'Preferencias': 'Preferences',
  '¿Necesitas ayuda?': 'Need help?',
  'Reporta los fallos que encuentres.': 'Report any problems you find.',
  'Reportar un fallo': 'Report an issue',
  'Espacio de trabajo': 'Workspace',
  'Idioma de la interfaz': 'Interface language',
  'Cambiar apariencia': 'Change appearance',
  'Modo oscuro': 'Dark mode',
  'Conectado a esta app local': 'Connected to this local app',
  'Servicio local desconectado': 'Local service disconnected',
  'Conectando al servicio local': 'Connecting to local service',
  'Cerrar aplicación': 'Close application',
  'Transcribe sin ceder privacidad': 'Transcribe without sacrificing privacy',
  'Añade tus medios, define el resultado y sigue cada trabajo desde aquí.': 'Add your media, choose the output and follow each job here.',
  'Whisper · motor local': 'Whisper · local engine',
  'Añade medios': 'Add media',
  'Puedes seleccionar varios archivos o importar una carpeta.': 'You can select multiple files or import a folder.',
  'Seleccionar archivos': 'Select files',
  'Añadir carpeta': 'Add folder',
  'Arrastra aquí audio o vídeo': 'Drop audio or video here',
  'La carga y validación se realizan archivo por archivo.': 'Files are uploaded and validated one at a time.',
  'Las cargas se guardan temporalmente en este equipo.': 'Uploads are stored temporarily on this computer.',
  'Este navegador no permite seleccionar carpetas; puedes arrastrar sus archivos o seleccionarlos individualmente.': 'This browser cannot select folders; drag their files here or select them individually.',
  'archivo(s) multimedia compatible(s) seleccionado(s)': 'compatible media file(s) selected',
  'incompatible(s) omitido(s)': 'incompatible file(s) skipped',
  'Ejemplos omitidos:': 'Skipped examples:',
  'Añadir a la cola': 'Add to queue',
  'Iniciar cola': 'Start queue',
  'Reanudar': 'Resume',
  'Pausar': 'Pause',
  'Cancelar': 'Cancel',
  'archivo(s) pendientes o activos': 'file(s) pending or active',
  'Pausa y cancelación se aplican en puntos de control; no interrumpen una inferencia en curso.': 'Pause and cancel take effect at checkpoints; they do not interrupt an inference in progress.',
  'Cola de transcripción': 'Transcription queue',
  'trabajo(s) · uno a la vez': 'job(s) · one at a time',
  'Procesamiento secuencial': 'Sequential processing',
  'Aún no hay archivos en la cola.': 'There are no files in the queue yet.',
  'Progreso de ': 'Progress of ',
  'Modelo:': 'Model:',
  'transcurridos': 'elapsed',
  'Progreso de corrección de ': 'Correction progress of ',
  '% de los fragmentos validados': '% of chunks validated',
  'Tiempo restante estimado:': 'Estimated time remaining:',
  'Aún no hay una estimación fiable. La carga del modelo y cada fragmento pueden tardar varios minutos en CPU.': 'There is no reliable estimate yet. Loading the model and each chunk can take several minutes on CPU.',
  'La transcripción original sigue disponible.': 'The original transcript is still available.',
  'Ver registro de corrección': 'View correction log',
  'Quitar': 'Remove',
  'Descargar': 'Download',
  'Dar forma al texto': 'Format text',
  'Cancelar corrección': 'Cancel correction',
  'Para corregir este texto, descarga el modelo seleccionado en': 'To correct this text, download the model selected in',
  'Configuración': 'Settings',
  'Perfiles provisionales pendientes de medir con voz natural. Calidad no garantiza mayor precisión ni memoria suficiente en todos los equipos. Temperatura de los perfiles: 0.': 'These preliminary profiles have yet to be measured with natural speech. Quality does not guarantee greater accuracy or sufficient memory on every computer. Profile temperature: 0.',
  'Perfil de transcripción': 'Transcription profile',
  'Rápido · tiny · beam 1': 'Fast · tiny · beam 1',
  'Equilibrado · small · beam 5': 'Balanced · small · beam 5',
  'Calidad · medium · beam 5': 'Quality · medium · beam 5',
  'Personalizado': 'Custom',
  'Rápido: menor espera, posible pérdida de precisión. Calidad: más recursos y espera.': 'Fast: less waiting, potentially less accuracy. Quality: more resources and waiting.',
  'el modelo Whisper': 'the Whisper model',
  'Whisper es el sistema que reconoce la voz y la convierte en texto. Los modelos pequeños suelen tardar menos y usar menos memoria; los grandes pueden captar más detalles y necesitan más recursos.': 'Whisper recognizes speech and converts it to text. Smaller models usually take less time and memory; larger models may capture more detail and require more resources.',
  'Modelo Whisper': 'Whisper model',
  'Consultando disponibilidad…': 'Checking availability…',
  '✓ Descargado en la caché local': '✓ Downloaded in the local cache',
  'No descargado; se descargará al transcribir (requiere Internet)': 'Not downloaded; it will be downloaded when transcribing (Internet required)',
  'Desinstalando…': 'Uninstalling…',
  'Desinstalar modelo de transcripción': 'Uninstall transcription model',
  'el formato de salida': 'the output format',
  'TXT es texto simple; SRT y VTT son subtítulos con marcas de tiempo; DOCX y ODT son documentos que puedes editar.': 'TXT is plain text; SRT and VTT are timestamped subtitles; DOCX and ODT are editable documents.',
  'Formato de salida': 'Output format',
  'el estilo del texto': 'the text style',
  'Elige entre recibir solo el texto o incluir marcas de tiempo para saber en qué momento se dijo cada frase.': 'Choose plain text or include timestamps to see when each phrase was spoken.',
  'Estilo del texto': 'Text style',
  'Texto corrido': 'Plain text',
  'Con marcas de tiempo': 'With timestamps',
  'Idioma': 'Language',
  'Auto detectar': 'Auto detect',
  'la temperatura': 'temperature',
  'Controla cuánto puede variar la elección de palabras. Un valor bajo suele dar resultados más consistentes; no se refiere a la temperatura del equipo.': 'Controls how much word choice can vary. A low value usually gives more consistent results; it does not refer to the computer temperature.',
  'Temperatura:': 'Temperature:',
  'la anchura de búsqueda': 'beam size',
  'Indica cuántas alternativas de palabras compara el modelo al transcribir. Un valor mayor puede tardar más y usar más recursos.': 'The number of word alternatives compared by the model during transcription. A higher value may take longer and use more resources.',
  'Anchura de búsqueda (1–10)': 'Beam size (1–10)',
  'la segmentación de archivos largos': 'long file segmentation',
  'Divide el audio en fragmentos de hasta 60 segundos. No garantiza mayor velocidad y puede perder contexto entre fragmentos. El archivo original no se modifica.': 'Splits audio into chunks of up to 60 seconds. This does not guarantee greater speed and may lose context between chunks. The original file is not modified.',
  'Segmentar archivos largos': 'Segment long files',
  'Modelo local de corrección': 'Local correction model',
  'Pequeño · 0,5B · ~1 GB': 'Small · 0.5B · ~1 GB',
  'Mediano · 1,5B · ~3,1 GB': 'Medium · 1.5B · ~3.1 GB',
  'Grande · 7B · ~15 GB': 'Large · 7B · ~15 GB',
  'Dar forma y corregir automáticamente': 'Format and correct automatically',
  '✓ Instalado y listo para usar sin conexión': '✓ Installed and ready for offline use',
  'Instalación en curso; espera a que se verifiquen los archivos': 'Installation in progress; wait for files to be verified',
  'Pendiente de descargar': 'Not downloaded',
  'Desinstalar modelo de corrección': 'Uninstall correction model',
  'Para desinstalar modelos, termina o cancela los trabajos pendientes y espera a que finalicen las descargas.': 'To uninstall models, finish or cancel pending jobs and wait for downloads to finish.',
  'La corrección usa CPU. El modelo grande puede requerir más de 30 GB de RAM. Puede equivocarse; revisa el resultado original.': 'Correction uses the CPU. The large model may require more than 30 GB of RAM. It can make mistakes; check the original result.',
  'Selección pendiente de guardar. Pulsa «Guardar configuración» para usar este modelo en los próximos trabajos.': 'Selection not yet saved. Click “Save settings” to use this model for future jobs.',
  'Descargar requiere Internet y aproximadamente': 'Downloading requires Internet and approximately',
  'GB de disco. Seleccionar un modelo no inicia su descarga.': 'GB of disk space. Selecting a model does not start its download.',
  'Solicitando descarga…': 'Requesting download…',
  'Descarga en curso…': 'Download in progress…',
  'Reintentar descarga': 'Retry download',
  'Descargar modelo': 'Download model',
  'Solicitando la descarga al servicio local…': 'Requesting download from the local service…',
  'Instalación completada': 'Installation complete',
  'Descarga interrumpida': 'Download interrupted',
  'Verificando archivos': 'Verifying files',
  'Preparando descarga': 'Preparing download',
  'Descargando': 'Downloading',
  'Tiempo transcurrido:': 'Time elapsed:',
  'Archivos del modelo completados': 'Model files completed',
  'El progreso cuenta archivos completos, no bytes. Los pesos pueden tardar varios minutos sin que avance el contador; aún no hay una ETA fiable.': 'Progress counts completed files, not bytes. Weights can take several minutes without the counter advancing; there is no reliable ETA yet.',
  'Sin nuevos archivos completados durante': 'No new files completed for',
  'Puede estar transfiriendo un archivo grande o esperando a la red. Si aparece un fallo, podrás reintentar.': 'A large file may be transferring or the network may be stalled. You can retry if an error occurs.',
  'Sin conexión con el servicio local. No se puede confirmar el estado actual de la descarga.': 'Disconnected from the local service. The current download status cannot be confirmed.',
  'Ya puedes usar este modelo. No hace falta volver a descargarlo.': 'You can now use this model. There is no need to download it again.',
  'Detalle:': 'Details:',
  'Revisa la conexión y el espacio en disco antes de reintentar.': 'Check your connection and disk space before retrying.',
  'Ver registro de instalación': 'View installation log',
  'Guardar configuración': 'Save settings',
  'Servicio accesible únicamente desde este equipo': 'Service accessible only from this computer',
  'Es la dirección de bucle local: significa que el servicio solo acepta conexiones desde este equipo, no desde otros equipos de la red.': 'This is the loopback address: the service only accepts connections from this computer, not from other computers on the network.',
  'Más información sobre ': 'More information about ',
  'Pequeño · 0,5B': 'Small · 0.5B',
  'Mediano · 1,5B': 'Medium · 1.5B',
  'Grande · 7B': 'Large · 7B',
  'Sin seleccionar': 'Not selected',
  'Terminada con avisos': 'Completed with warnings',
  'En espera': 'Pending',
  'Corrigiendo': 'Correcting',
  'Cancelando': 'Cancelling',
  'Corrección terminada': 'Correction complete',
  'Corrección cancelada': 'Correction cancelled',
  'Error de corrección': 'Correction error',
  'No se pudo guardar la preferencia de apariencia en este navegador.': 'Could not save the appearance preference in this browser.',
  'No se pudo leer la preferencia de apariencia en este navegador.': 'Could not read the appearance preference in this browser.',
  'No se encontraron archivos en la carpeta seleccionada; puede estar vacía o no contener medios compatibles.': 'No files were found in the selected folder; it may be empty or contain no compatible media.',
  'No se encontró ningún archivo multimedia compatible en la selección.': 'No compatible media files were found in the selection.',
  'La carpeta seleccionada no contiene archivos para añadir.': 'The selected folder contains no files to add.',
  'Selecciona al menos un archivo multimedia.': 'Select at least one media file.',
  'validando audio/vídeo…': 'validating audio/video…',
  'archivo(s) añadido(s) a la cola.': 'file(s) added to the queue.',
  'archivo(s) incompatible(s) omitido(s).': 'incompatible file(s) skipped.',
  'No se pudieron añadir': 'Could not add',
  'Configuración guardada': 'Settings saved',
  'Procesamiento iniciado.': 'Processing started.',
  'Corrección': 'Correction',
  '¿Desinstalar': 'Uninstall',
  'Se borrarán sus archivos locales, no tus transcripciones.': 'Its local files will be deleted, not your transcripts.',
  'Se descargará de nuevo al transcribir con este modelo. La caché puede estar compartida con otras aplicaciones.': 'It will be downloaded again when transcribing with this model. The cache may be shared with other applications.',
  'Tendrás que descargarlo de nuevo antes de corregir.': 'You will need to download it again before correcting.',
  'Desinstalando': 'Uninstalling',
  'desinstalado. Tus transcripciones se conservan.': 'uninstalled. Your transcripts are preserved.',
  '¿Cerrar Transcriptor IA? El trabajo activo se cancelará; las transcripciones completadas se conservarán.': 'Close Transcriptor IA? The active job will be cancelled; completed transcripts will be preserved.',
  'Cerrando el servicio local y limpiando cargas temporales…': 'Closing the local service and cleaning up temporary uploads…',
  'Cierre solicitado. Se conservarán las transcripciones completadas; puedes cerrar esta pestaña.': 'Shutdown requested. Completed transcripts will be preserved; you can close this tab.',
  'Se produjo un error inesperado en la interfaz local.': 'An unexpected error occurred in the local interface.',
  'En cola': 'Queued',
  'Iniciando': 'Starting',
  'Iniciado': 'Started',
  'Creado': 'Created',
  'Cancelado': 'Cancelled',
  'Cancelada': 'Cancelled',
  'Completado': 'Completed',
  'Completada': 'Completed',
  'Pausado': 'Paused',
  'Reanudando': 'Resuming',
  'Cancelado al cerrar': 'Cancelled on shutdown',
  'Cancelando al cerrar': 'Cancelling on shutdown',
  'Modelo cargado': 'Model loaded',
  'Guardando archivo': 'Saving file',
  'Corrigiendo texto': 'Correcting text',
  'El modelo ya está instalado y verificado.': 'The model is already installed and verified.',
  'Conectando con Hugging Face y consultando los archivos del modelo.': 'Connecting to Hugging Face and checking model files.',
  'Descarga recibida. Verificando los archivos y los pesos del modelo.': 'Download received. Verifying model files and weights.',
  'Modelo instalado y verificado. Listo para usar sin conexión.': 'Model installed and verified. Ready for offline use.',
  'Se ha retirado «Modo rápido»: no aplicaba una optimización real. Tus demás ajustes se conservan.': '“Fast mode” has been removed because it did not provide a real optimization. Your other settings have been preserved.',
};

export type UiLanguage = 'es' | 'en';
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

  t(text: string): string {
    if (this.language === 'es') return text;
    const segment = /^(Preparando segmento|Transcribiendo segmento|Procesando resultado segmento) (\d+\/\d+)$/.exec(text);
    if (segment) {
      const labels: Record<string, string> = {
        'Preparando segmento': 'Preparing segment',
        'Transcribiendo segmento': 'Transcribing segment',
        'Procesando resultado segmento': 'Processing result for segment',
      };
      return `${labels[segment[1]]} ${segment[2]}`;
    }
    return ENGLISH[text] ?? text;
  }

  private updateDocumentLanguage(): void {
    document.documentElement.lang = this.language;
  }
}
