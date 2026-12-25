# 🎙️ Transcriptor IA

Convierte audio y vídeo en texto con Whisper. La transcripción y la corrección
se ejecutan en tu equipo: el audio y el texto no se envían a un servicio de IA.
La descarga de la aplicación, las dependencias y los modelos requiere Internet;
una vez instalados los modelos elegidos, el procesamiento funciona sin conexión.

> [!IMPORTANT]
> 🔒 **Privacidad:** tus archivos se procesan en este equipo. Internet solo es
> necesario para instalar la aplicación y descargar los modelos.

## 🧭 Encuentra lo que buscas

- 🚀 [Instalar y abrir](#instalacion)
- 🎧 [Transcribir audio o vídeo](#transcribir)
- ✍️ [Corregir una transcripción](#correccion)
- 🔒 [Archivos y privacidad](#archivos)
- 🛠️ [Solucionar problemas](#problemas)
- 👩‍💻 [Guía de desarrollo](README.md)

<a id="instalacion"></a>
## 🚀 Instalar y abrir

### 1️⃣ Descarga el proyecto

Abre el [repositorio de Transcriptor IA](https://github.com/IsaacCepasDeFrutos/Transcriptor-IA),
pulsa **Code → Download ZIP** y extrae el archivo en una carpeta de tu equipo.
También puedes clonarlo con Git:

```bash
git clone https://github.com/IsaacCepasDeFrutos/Transcriptor-IA.git
```

### 2️⃣ Ejecuta el instalador de tu sistema

**🪟 Windows:** abre la carpeta extraída y ejecuta `INSTALAR.bat` con doble clic.
Cuando termine, abre el acceso directo `Transcriptor IA.lnk` o ejecuta
`EJECUTAR.bat` desde esa carpeta.

**🐧 Linux y 🍎 macOS:** abre una terminal en la carpeta extraída y ejecuta:

```bash
bash INSTALAR.sh
```

Cuando termine, ejecuta `./TranscriptorIA.sh` desde esa misma carpeta.

El instalador prepara las dependencias, descarga el modelo de corrección
recomendado y compila la aplicación en tu equipo. Necesita conexión y puede
requerir herramientas previas o permisos para instalar dependencias del sistema:
sigue los mensajes que aparezcan. En Linux/macOS, Node.js y npm deben estar
disponibles si hay que compilar la interfaz. Whisper descarga el modelo elegido
la primera vez que se utiliza. No necesitas descargar artefactos de GitHub Actions.

La aplicación abre la interfaz en tu navegador y el servicio escucha solo en
este equipo.

Para desarrollo y otras opciones de compilación consulta [README.md](README.md).

<a id="gpu"></a>
### ⚡ Usar la GPU

- **Windows y Linux:** tarjetas NVIDIA con el driver actualizado. Las RTX 50
  necesitan el driver R570 o posterior; se recomienda R595 o posterior.
- **Mac con Apple Silicon (M1 o posterior):** macOS 15 o posterior.
- **Resto de equipos:** se usa la CPU. Va más lenta, pero siempre funciona.

El instalador detecta la GPU, instala la versión de PyTorch adecuada y comprueba
que funciona. La aplicación repite la comprobación al abrirse: si la GPU falla,
usa la CPU y explica en `app.log` qué hacer.

Si tienes una GPU y la transcripción va lenta:

1. Actualiza el driver de la tarjeta gráfica (NVIDIA) o macOS.
2. Vuelve a ejecutar `INSTALAR.bat` o `bash INSTALAR.sh`.
3. Comprueba el resultado desde la carpeta del proyecto con
   `venv\Scripts\python -m transcribe.device --smoke` en Windows o
   `venv/bin/python -m transcribe.device --smoke` en Linux/macOS. Si la GPU se
   usa, el informe termina con «Resultado: la GPU se usa». Si no, indica el
   motivo y qué hacer.

En Linux/macOS, `bash install.sh --cpu --compile` instala igual que
`INSTALAR.sh`, pero fuerza el uso de la CPU.

<a id="transcribir"></a>
## 🎧 Transcribir

1. Abre Transcriptor IA. Elige **Seleccionar archivos**, **Añadir carpeta** o
   arrastra los archivos; después pulsa **Añadir a la cola**.
2. En **Configuración**, selecciona perfil, modelo, idioma y formato. Los
   perfiles Rápido, Equilibrado y Calidad son orientativos; Personalizado permite
   ajustar modelo, temperatura y anchura de búsqueda. Pulsa **Guardar
   configuración** o inicia la cola para guardar los ajustes mostrados.
3. Pulsa **Iniciar cola**. Los trabajos se procesan uno a uno. Puedes pausarlos
   o cancelarlos; la acción se aplica en el siguiente punto de control, no
   interrumpe una inferencia en curso.
4. Descarga el resultado desde la fila del trabajo. Pulsa **Cerrar aplicación**
   para detener el servicio, esperando o cancelando el trabajo en curso.
   Al cerrar la última pestaña tienes unos 2 minutos para volver a abrirla
   (algo más si el navegador no notifica el cierre).
   Tras 15 minutos sin interacción aparece una cuenta atrás de 30 segundos:
   pulsa **Mantener abierta** para evitar el cierre. Puedes cambiar el plazo
   o desactivar el cierre por inactividad en **Configuración**. El cierre
   automático espera a que terminen la cola en ejecución y las transferencias.
   La cola sin iniciar no se guarda al cerrar.

Se admiten, entre otros, MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, MP4, MOV,
MKV, AVI y WEBM, siempre que FFmpeg pueda leer una pista de audio válida.
La selección de carpetas necesita un navegador compatible con `webkitdirectory`;
si no aparece, selecciona o arrastra los archivos individualmente. Se conservan
las subcarpetas de las carpetas seleccionadas.

Los formatos de salida son TXT, DOCX, ODT, SRT y VTT. Los subtítulos requieren
segmentos de Whisper con tiempos válidos; si no existen, se informa de un error
en vez de inventar tiempos. Segmentar archivos largos crea fragmentos de hasta
60 segundos: ofrece más puntos de control, pero puede perder contexto y no
garantiza mayor velocidad.

<a id="correccion"></a>
## ✍️ Corrección de texto

La corrección local está activada por defecto para TXT, DOCX y ODT. También
puedes usar **Dar forma al texto** después de transcribir. Genera un documento
separado y conserva el original; no modifica SRT ni VTT.

> [!WARNING]
> La corrección puede cambiar u omitir detalles. Revisa siempre el resultado
> frente al original y, si hace falta, frente al audio.

Si el modelo seleccionado no está instalado, pulsa **Descargar modelo** en
Configuración; seleccionarlo por sí solo no inicia la descarga. El modelo
Pequeño ocupa aproximadamente 1 GB, el Mediano 3,1 GB y el Grande 15 GB de
disco. La corrección usa CPU y puede necesitar varios GB de memoria; Grande
puede superar los 30 GB. El progreso y el tiempo restante son estimaciones.

El corrector conserva los saltos y párrafos originales; por ahora no crea nuevos
párrafos a partir de las pausas del audio. Rechaza algunos cambios sospechosos y
muestra un aviso cuando conserva pasajes originales. **No garantiza que el
resultado sea fiel**: revisa el texto corregido frente al original y, si es
necesario, frente al audio.

Si una respuesta queda truncada, la aplicación reintenta ese fragmento dividido
en partes más pequeñas. Si sigue fallando, conserva la transcripción original;
puedes reintentar la corrección con otro modelo sin volver a transcribir.

<a id="archivos"></a>
## 🔒 Archivos y privacidad

La aplicación guarda configuración, registros, modelos de corrección y
transcripciones en el directorio de datos:

| Sistema | Directorio |
|---|---|
| Windows | `%APPDATA%\TranscriptorIA` |
| macOS | `~/Library/Application Support/TranscriptorIA` |
| Linux | `~/.local/share/TranscriptorIA` |

Las salidas están en `Transcripciones`; la carga temporal pasa por
`web_uploads`. La configuración está en `user_config.json` y el registro de
la aplicación en `app.log`. Al iniciar normalmente la aplicación, la caché de
Whisper se configura bajo `models/whisper` dentro de ese directorio.
Las descargas del navegador también pueden crear copias en su carpeta habitual.
Los archivos se procesan localmente, pero cualquier persona con acceso a estos
directorios podría leerlos.

En Configuración puedes desinstalar modelos concretos sin borrar transcripciones.
Los scripts de desinstalación del proyecto pueden eliminar datos de usuario:
haz una copia de tus transcripciones antes de ejecutarlos y revisa sus mensajes.

<a id="problemas"></a>
## 🛠️ Problemas frecuentes

- **El modelo no está disponible:** conecta Internet para la primera descarga.
  Whisper se descarga al transcribir; el modelo de corrección se descarga desde
  Configuración. Comprueba el espacio libre si falla.
- **Corrección lenta o error de memoria:** cierra otras aplicaciones o selecciona
  un modelo de corrección más pequeño y guarda la configuración. Puedes
  reintentar sin repetir la transcripción.
- **Error al procesar un archivo:** comprueba que contenga audio reproducible,
  que haya espacio libre y consulta el mensaje y el registro del trabajo.
- **Instalación fallida:** consulta `install.log` en el directorio del proyecto;
  si falla la creación del entorno virtual en Windows, revisa las líneas
  `Python venv` para conocer el error de Python. Comprueba los permisos, el
  espacio disponible y la instalación de Python según el mensaje. Si Python no
  puede cargar su biblioteca estándar, el instalador intenta descargar una
  copia local; necesita Internet. Si también falla, revisa `PYTHONHOME` y
  `PYTHONPATH` y el diagnóstico de `install.log`. En
  Linux/macOS el instalador indica otra ruta si no puede escribir allí.
- **No se abre la aplicación:** comprueba que la instalación haya terminado y
  vuelve a ejecutar el lanzador de tu sistema desde la carpeta del proyecto.

La duración depende del equipo, el modelo, el idioma y el audio; no hay un
tiempo garantizado. Al solicitar ayuda, evita compartir grabaciones, textos o
registros privados sin revisarlos antes.
