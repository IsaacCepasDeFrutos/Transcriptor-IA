# 🎙️ Transcriptor IA

**Transcribe audio y video a texto usando Inteligencia Artificial**

---

## 🚀 Aplicación empaquetada

Descarga el artefacto para tu sistema y arquitectura:

- Windows x64: ZIP con `TranscriptorIA.exe` y todos sus recursos.
- macOS Intel y Apple Silicon: ZIP con `TranscriptorIA.app`.
- Debian/Ubuntu x86_64: paquete `.deb`.
- Fedora/RHEL y otras distribuciones compatibles x86_64: paquete `.rpm`.
- Arch Linux x86_64: `PKGBUILD` y archivo de aplicación requeridos por `makepkg`.

Los paquetes Linux se construyen para x86_64 con glibc 2.35 o posterior.

Abre el ejecutable, la app o el paquete instalado para iniciar el backend local y la interfaz en el navegador predeterminado. La aplicación empaquetada no requiere Python, Node.js ni FFmpeg instalados.

Los paquetes no están firmados ni notarizados. Windows SmartScreen puede mostrar una advertencia y macOS Gatekeeper puede solicitar autorización manual.

---

## 💡 ¿Qué hace esta aplicación?

Convierte archivos de **audio** y **video** en **texto escrito** de forma automática.

### ✨ Características

- 📝 Transcribe audio y video a texto
- 🌍 Soporta múltiples idiomas (español, inglés, francés, alemán, etc.)
- 💻 El procesamiento es **local**; tras instalar y descargar el modelo, transcribir no necesita internet
- 🔒 **Privacidad total**: tus archivos nunca salen de tu computadora
- ⚡ Rápido y preciso gracias a OpenAI Whisper
- 🎯 Interfaz Angular local en el navegador, sin servicios alojados
- 📋 Cola por lotes con progreso, pausa, reanudación, cancelación y descarga
- 📂 Selección recursiva de carpetas completas; las transcripciones conservan las subcarpetas
- 🔒 El botón de cierre detiene el backend; cerrar la última pestaña del navegador lo detiene al expirar el heartbeat (normalmente unos 6 minutos)

### 📂 Formatos Soportados

**Audio:** MP3, WAV, M4A, FLAC, OGG, WMA, AAC  
**Video:** MP4, AVI, MKV, MOV, WMV, FLV, WEBM

Al añadir una carpeta se omiten los formatos no admitidos y se comprueba que cada archivo tenga una pista de audio con metadatos válidos. Los errores que solo se detectan al decodificar el contenido se notifican durante la transcripción. La selección de carpetas requiere un navegador de escritorio actual compatible con `webkitdirectory`. Si no aparece «Añadir carpeta», puedes arrastrar los archivos o seleccionarlos de forma individual.

---

## 📖 Cómo Usar la Aplicación

1. **Abre la aplicación** (`TranscriptorIA.exe`, `TranscriptorIA.app` o el lanzador instalado)
2. **Selecciona archivos o pulsa «Añadir carpeta»** para incluir los medios de una carpeta y sus subcarpetas
3. **Configura el modelo, idioma y formato** de la transcripción

La corrección local se activa por defecto para TXT, DOCX y ODT. También puedes
iniciarla con «Dar forma al texto» tras la transcripción y descargar el resultado
por separado; el original se conserva. Los subtítulos SRT y VTT no se modifican.
La configuración permite elegir otro modelo: si falta, se pide confirmación para
descargarlo. La corrección funciona sin conexión después de la descarga, usa CPU
y puede requerir varios GB de memoria. Conserva los saltos y párrafos existentes,
sin crear párrafos nuevos automáticamente. El modelo puede equivocarse o alterar
detalles: compara siempre el texto corregido con el original.
4. **Haz click en "Iniciar cola"**
5. **Espera** a que termine (el tiempo depende de la duración del archivo)
6. **Descarga el resultado** desde la fila del trabajo completado

---

## ❓ Preguntas Frecuentes

### ¿Necesito internet?
La transcripción es local. La descarga de la aplicación y la primera descarga del modelo Whisper necesitan internet; después el modelo queda en caché local.

### ¿Mis archivos se suben a algún servidor?
**No.** Todo se procesa en tu computadora. Tus archivos nunca salen de aquí.

### ¿Cuánto tiempo tarda?
Depende del tamaño del archivo. Por lo general:
- Audio de 5 minutos: ~1-2 minutos
- Audio de 30 minutos: ~5-10 minutos
- Video de 1 hora: ~15-25 minutos

### ¿En qué idiomas funciona?
Español, inglés, francés, alemán, italiano, portugués, holandés, polaco, ruso, japonés, chino, coreano, árabe, turco, y muchos más.

### La aplicación va lenta, ¿qué puedo hacer?
Es normal en computadoras sin GPU. La primera vez que transcribes puede tardar más porque descarga el modelo de IA (una sola vez).

### ¿Puedo transcribir varios archivos a la vez?
Sí. Se procesan en secuencia desde la cola.

---

## 🛠️ Solución de Problemas

### "No se puede abrir la aplicación"
- Windows: confirma la advertencia de SmartScreen si confías en el artefacto descargado.
- macOS: autoriza la app en Gatekeeper; los paquetes actuales no incluyen firma ni notarización.

### "Error al transcribir"
- Verifica que el archivo no esté dañado
- Prueba con otro archivo para descartar problemas
- Asegúrate de tener suficiente espacio en disco

### "La instalación falló"
- Verifica tu conexión a internet (solo para la instalación)
- Ejecuta `INSTALAR.bat` como administrador
- Desactiva temporalmente el antivirus si lo bloquea

---

## 📞 Soporte

Si tienes problemas o preguntas:
1. Revisa la carpeta del proyecto → `install.log` (contiene detalles de la instalación)
2. Abre un issue en GitHub con el error detallado

---

## 📄 Licencia

Este proyecto utiliza tecnología de código abierto (OpenAI Whisper).

---

## 🔧 Información Técnica

Si eres desarrollador y quieres modificar el código, consulta el archivo [README.md](README.md).
