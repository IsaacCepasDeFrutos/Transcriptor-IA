# 🎙️ Transcriptor IA · Guía para desarrolladores

**Transcripción local con OpenAI Whisper y corrección opcional con Qwen**

> [!TIP]
> 👋 **¿Solo quieres usar la aplicación?** Ve directamente a la
> [guía de instalación para usuarios](LEEME.md).

---

## 🧭 Navegación rápida

- 🏗️ [Arquitectura](#arquitectura)
- 🚀 [Instalación y ejecución](#instalacion)
- ✨ [Características](#caracteristicas)
- 📦 [Qué hace el instalador](#instalador)
- 🧠 [Modelos Whisper](#modelos)
- 📁 [Archivos y privacidad](#archivos)
- ✅ [Requisitos](#requisitos)
- 🛠️ [Solución de problemas y pruebas](#problemas)
- 📊 [Rendimiento y benchmarks](#rendimiento)
- 🔗 [Enlaces útiles](#enlaces)

> [!NOTE]
> 🟢 **Procesamiento:** local, en tu equipo.
>
> 🌐 **Instalación y modelos:** requieren conexión para descargar dependencias
> y pesos; después, los modelos instalados se pueden usar sin conexión.

<a id="arquitectura"></a>
## 📐 Arquitectura del Proyecto

### Estructura de Carpetas

```
Transcriptor-IA/
├── main.py                    # Arranca el servicio local y abre el navegador
├── app_config.py              # Configuración central y paths
├── frontend/                  # Aplicación Angular/TypeScript
│   ├── src/                   # Componentes y cliente de API local
│   └── package-lock.json      # Dependencias de build fijadas
├── packaging/                 # Build nativo, dependencias y paquetes Linux
├── ui/                        # Servicio web local y recursos compilados
│   ├── web.py                # API loopback, cola y workers
│   ├── web_dist/browser/     # Build Angular (generado, no versionado)
│   └── event_bus.py          # Sistema de eventos para comunicación
│
├── transcribe/               # Whisper, trabajos, validación y corrector local
├── benchmarks/               # Arnés de evaluación reproducible
├── tests/                    # Pruebas automatizadas
├── INSTALAR.bat / INSTALAR.sh
├── install.ps1 / install.sh  # Instaladores y compilación local
└── DESINSTALAR.* / uninstall.* # Desinstaladores
```

`venv/`, `build/`, `dist/` y `ui/web_dist/` son recursos locales generados y no
están versionados. Algunos son necesarios para ejecutar una instalación ya
preparada; no deben borrarse mientras estén en uso.

### Flujo de Datos

```
Usuario (navegador local)
    ↓
API local (127.0.0.1)
    ↓
Servicio de cola y validación (ui/web.py, transcribe/media.py)
    ↓
Worker y gestor del modelo (transcribe/worker.py, model_manager.py)
    ↓
FFmpeg + OpenAI Whisper → transcripción original
    ↓
Corrector local opcional (transcribe/text_correction.py) → copia corregida
```

---

<a id="instalacion"></a>
## 🚀 Instalación para Desarrollo

### Instalación con los lanzadores

```powershell
.\INSTALAR.bat
```

Descarga y extrae el repositorio, o clónalo con Git, antes de ejecutar el
instalador desde su carpeta. En Linux/macOS, ejecuta `bash INSTALAR.sh`.
Los lanzadores preparan el entorno y
solicitan la compilación. Para instalar sin compilar usa `.\install.ps1` en
Windows o `bash install.sh` en Linux/macOS. Los instaladores descargan
dependencias y el modelo de corrección recomendado; requieren red y pueden
necesitar herramientas y permisos del sistema. En Linux/macOS necesitan Node.js
y npm ya disponibles si la interfaz requiere compilación. El modelo Whisper
seleccionado se descarga en su primer uso.

En Windows, el instalador comprueba el entorno virtual y repara los archivos necesarios si está incompleto, sin vaciar su carpeta.
Si el Python detectado no puede cargar su biblioteca estándar o `venv`, descarga
Python 3.11.9 desde NuGet en `pythonenv-3.11.9` dentro del proyecto, sin modificar
la instalación de Python del sistema. Esta alternativa necesita Internet y debe
conservarse mientras se use el entorno virtual creado con ella.
El corrector instala una versión de Transformers compatible con el Python del
entorno virtual, también cuando se reutiliza un entorno con Python 3.14.
Los instaladores retiran `torchvision` del entorno virtual: no es necesario para
Whisper ni para Qwen y una versión incompatible con PyTorch impide cargar el
corrector (`operator torchvision::nms does not exist`). Si aparece este error en
una instalación existente, cierra la aplicación, activa su entorno virtual,
ejecuta `python -m pip uninstall torchvision` y vuelve a abrirla. No es necesario
borrar el entorno ni descargar los modelos de nuevo.

### Ejecutar desde código fuente

```powershell
.\venv\Scripts\Activate.ps1
python main.py
```

En Linux/macOS: `source venv/bin/activate` y `python main.py`. Prepara antes
las dependencias con el instalador correspondiente y ten disponibles `ffmpeg`
y `ffprobe`.

Antes de ejecutar desde el código fuente, instala una versión compatible con Angular 20 (Node.js 20.19+, 22.12+ o 24.x) y compila el frontend:

```powershell
cd frontend
npm ci
npm run build
cd ..
```

Los instaladores compilan la interfaz si hace falta; las aplicaciones empaquetadas no requieren Node.js. En Windows, si falta Node.js/npm o la versión no cumple los requisitos del proyecto, el instalador descarga Node.js 26.14.0 desde nodejs.org, verifica su SHA-256 y lo usa temporalmente sin modificar la instalación del sistema. Esto requiere conexión a Internet; Angular 20 no soporta oficialmente Node.js 26. La aplicación inicia el servicio local y abre Angular en el navegador predeterminado. Usa **Cerrar aplicación** para detener el servicio y cancelar el trabajo activo. El servidor escucha únicamente en `127.0.0.1`; los archivos se procesan en este equipo, se transfieren por bloques y las cargas temporales se eliminan al finalizar. Las transcripciones quedan en la carpeta de datos de Transcriptor IA.

La aplicación analiza la duración y la pista de audio con `ffprobe`, sin decodificar el archivo completo al añadirlo. Si ejecutas desde código fuente, instala FFmpeg con `ffprobe`; las compilaciones de `packaging/build_native.py` incluyen ambos. Las compilaciones locales mediante los instaladores solo empaquetan FFmpeg si se encuentra en la carpeta local `ffmpeg/`; en caso contrario necesitan los binarios en el sistema. Los errores que solo aparecen al decodificar el contenido se notifican durante la transcripción.

### 🏗️ Crear la aplicación nativa

El workflow manual **Native application builds** compila en runners de GitHub
para Windows x64, macOS Intel, macOS Apple Silicon y Linux x86_64, y ejecuta
las pruebas de Python. Es una herramienta de desarrollo; para instalar la
aplicación en un equipo se recomienda descargar el proyecto y ejecutar su
instalador local, como se explica en [LEEME.md](LEEME.md). Los commits, las pull
requests y los merges no ejecutan el workflow automáticamente.

Para reproducirlo localmente, instala Node.js 22 y Python 3.11, compila Angular y ejecuta:

```bash
cd frontend
npm ci
npm run build
cd ..
python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r packaging/requirements-build.txt
bash packaging/build_ffmpeg.sh
python packaging/build_native.py
```

En Unix, `build_ffmpeg.sh` requiere un compilador C, `make`, `curl`, `tar`, `xz` y `sha256sum`; la build nativa de Windows usa MSYS2/MINGW64. En Linux, instala `dpkg-deb` y `rpmbuild` y ejecuta `python packaging/build_linux_packages.py` para crear `.deb`, `.rpm` y el directorio con `PKGBUILD` para Arch. Las aplicaciones empaquetadas incluyen Python, dependencias, FFmpeg y Angular; no requieren Node.js, Python ni FFmpeg instalados. El modelo Whisper no se incluye: se descarga al realizar la primera transcripción y queda guardado localmente.

El workflow genera ZIP para Windows y macOS y paquetes Debian/RPM o una receta
Arch para Linux. El paquete Linux se construye en Ubuntu 22.04 y requiere una
distribución x86_64 con glibc 2.35 o posterior. Estos resultados no incluyen
certificados de firma ni notarización.

La aplicación inicia el backend local y abre Angular en el navegador predeterminado. El selector junto al modo claro/oscuro permite elegir español o inglés para la interfaz y guarda la preferencia en el navegador, independientemente del idioma de transcripción. Los detalles técnicos generados por el servicio pueden aparecer en su idioma original. El selector de sol y luna cambia entre modo claro y oscuro; la preferencia se guarda en el navegador.

**Cerrar aplicación** pide confirmación y permite esperar a que termine el trabajo en curso o cancelarlo. Al cerrar la última pestaña hay unos 2 minutos de margen para volver a abrirla. Si el navegador no notifica el cierre, el servicio espera 2 minutos y 15 segundos sin señales de ninguna pestaña. Una suspensión prolongada del navegador también puede interrumpir esas señales.

Con la página abierta, tras **15 minutos sin interacción** aparece una cuenta atrás de 30 segundos. Pulsa **Mantener abierta** para reiniciar el plazo. En **Configuración** puedes cambiar los minutos o desactivar solo el cierre por inactividad. El cierre automático espera a que terminen la cola en ejecución y las transferencias; si hay un trabajo en pausa, reanúdalo o cancélalo. El aviso de cierre pendiente se puede cancelar. La cola sin iniciar no se guarda al cerrar.

Los textos de interfaz se mantienen en `frontend/src/app/locale.es.ts` y `locale.en.ts` con las mismas claves semánticas y parámetros `{nombre}`. Los estados de trabajos y fases de descarga usan códigos de la API; los detalles, avisos y registros del backend se conservan sin traducir. Los estados rutinarios originales están disponibles en «Ver estado original».

### 🪟 Compilación heredada de Windows

```powershell
# Instalar y compilar en un solo paso
.\install.ps1 -Compile

# O compilar después de instalar
.\install.ps1 -CompileOnly

# Compilar en un solo archivo
.\install.ps1 -CompileOnly -OneFile

# Compilar con consola debug
.\install.ps1 -CompileOnly -Console
```

---

<a id="caracteristicas"></a>
## ✨ Características

- ✅ **Transcripción Local**: Sin enviar datos a la nube
- ✅ **Múltiples Formatos**: MP3, WAV, MP4, MOV, FLAC, OGG, M4A, AAC, WMA
- ✅ **Procesamiento por lotes**: Selecciona o arrastra varios archivos multimedia
- ✅ **Carpetas completas**: «Añadir carpeta» busca medios también en subcarpetas y conserva esa estructura en `Transcripciones`
- ✅ **Segmentación opcional**: Divide archivos largos en fragmentos de hasta 60 segundos
- ✅ **Formatos de Salida**: TXT, SRT, VTT, DOCX, ODT
- ✅ **Interfaz Angular local**: cola, progreso, pausa/reanudación, cancelación y descarga
- ✅ **Corrección local**: corrección contextual con descarga independiente del original
- ✅ **Auto-detección**: Selecciona automáticamente CPU o GPU

### ✍️ Formato y corrección de transcripciones

> [!WARNING]
> La corrección puede cambiar u omitir detalles. Conserva el original y revisa
> siempre el texto corregido frente a la transcripción original y, si hace
> falta, frente al audio.

La corrección se aplica a TXT, DOCX y ODT, automáticamente por defecto o con
«Dar forma al texto» en la cola. Mantiene el original y ofrece una segunda
descarga. SRT y VTT no se corrigen ni se modifican. La corrección funciona en
CPU y puede tardar y consumir varios GB de memoria; su progreso y ETA son
estimaciones por fragmentos y la cancelación espera al punto de control.
Se preservan los saltos de línea y párrafos del original: el corrector no crea
párrafos nuevos automáticamente ni utiliza las pausas o marcas de tiempo del audio.

Los instaladores descargan el modelo local recomendado según la memoria física:
Qwen2.5 0.5B (aprox. 1 GB) o 1.5B (aprox. 3,1 GB con al menos 16 GiB de RAM).
En configuración se puede seleccionar también 7B (aprox. 15 GB). Seleccionar un
modelo no inicia su descarga: pulsa «Descargar modelo» si todavía no está
instalado; después funciona sin conexión. Las aplicaciones distribuidas ya compiladas requieren descargarlo
desde configuración si todavía no está instalado. Para ejecutar desde código
fuente, instala `packaging/requirements-runtime.txt` y descarga el modelo desde
la interfaz. Guarda la configuración después de cambiar el modelo.

Debajo del estado de cada modelo hay un botón independiente para desinstalarlo,
con confirmación y sin borrar transcripciones ni cambiar el modelo seleccionado.
Primero termina o cancela los trabajos pendientes y espera a que finalicen las
descargas. El corrector también permite eliminar una instalación incompleta.
Al iniciar normalmente la aplicación, `app_config.py` establece `XDG_CACHE_HOME`
en el subdirectorio `models` del directorio de datos, por lo que Whisper usa
`models/whisper`. Si se utiliza el servicio por separado, sin importar
`app_config.py`, usa `XDG_CACHE_HOME/whisper` o `~/.cache/whisper`. Puede
compartirse con otras aplicaciones; Whisper se descargará de nuevo al utilizar
ese modelo. El corrector requiere pulsar «Descargar modelo» de nuevo.

La instalación muestra sus fases (preparación, descarga, verificación y resultado),
tiempo transcurrido y un registro desplegable con horas. La barra cuenta archivos
completos, no bytes: un archivo de pesos grande puede tardar sin que avance el
contador. No se muestra una ETA de descarga inventada. Los fallos permiten
reintentar y el modelo solo se anuncia disponible después de verificarlo.
La cola incluye un registro independiente de corrección, el modelo utilizado,
el fragmento que se procesa y los avisos o errores finales. Mientras se carga
el modelo o se procesa el primer fragmento, la barra es indeterminada.

Los errores de memoria del corrector se diagnostican en **Windows, Linux y
macOS**, tanto al cargar el modelo como durante la corrección: `MemoryError`,
`ENOMEM`, errores nativos de memoria de Windows (incluido **1455**) y errores
de asignación de los motores (`DefaultCPUAllocator`, `std::bad_alloc`).
El registro conserva el detalle técnico junto a las recomendaciones:

- **Windows:** liberar memoria y revisar el archivo de paginación y el espacio libre.
- **Linux:** revisar RAM, swap y límites de memoria del proceso o contenedor.
- **macOS:** revisar la presión de memoria en Monitor de Actividad y el espacio
  libre; el sistema administra la memoria virtual automáticamente.

La carga actual usa CPU y float32; Grande (7B) puede superar los 30 GB de memoria.
Selecciona un modelo más pequeño, guarda la configuración y vuelve a pulsar
«Dar forma al texto» sobre la transcripción existente. No es necesario volver a
transcribir ni descargar un modelo ya instalado. La aplicación no cambia el
modelo ni modifica la paginación o la swap automáticamente. Ampliar la memoria
virtual no garantiza un rendimiento adecuado. Si el sistema operativo termina
forzosamente el proceso por falta de memoria (por ejemplo, OOM killer/SIGKILL),
esa terminación no puede capturarse desde el propio proceso.

Los modelos pueden cambiar el significado, inventar u omitir detalles. La
aplicación descarta algunos cambios sospechosos, conserva los pasajes originales
afectados y mantiene las correcciones y el formato que superan la validación.
La validación también rechaza escrituras nuevas dentro de una palabra y
reformulaciones demasiado diferentes, aunque no puede detectar todos los errores.
En ese caso muestra un aviso al terminar; si no puede validar el fragmento
reconstruido, lo conserva completo sin cambios. Esto no garantiza fidelidad.
Revisa siempre la versión corregida frente al original y, cuando sea necesario,
frente al audio. Si la corrección falla, el original permanece disponible.

La selección de carpetas usa la capacidad `webkitdirectory` disponible en navegadores de escritorio actuales. Si el navegador no ofrece esa capacidad, se pueden arrastrar archivos o seleccionarlos individualmente. Se comprueba la extensión y la existencia de una pista de audio con metadatos válidos; errores que solo aparecen al decodificar se notifican durante la transcripción.

<a id="instalador"></a>
## 📦 ¿Qué hace el instalador?

1. Prepara la interfaz Angular cuando es necesario.
2. Detecta el hardware y configura Python, PyTorch, Whisper y el modelo sugerido.
3. Instala el motor de corrección y descarga el modelo de Qwen recomendado.
4. Comprueba FFmpeg y, si falta, intenta instalarlo: portable en Windows o mediante
   el gestor del sistema en Linux/macOS, según disponibilidad.
5. Guarda la configuración, verifica la instalación y, con los lanzadores
   `INSTALAR.*` o las opciones de compilación, genera una aplicación local.

La selección del modelo es orientativa, no una garantía de que sea óptimo.
Si falta una herramienta o falla una descarga, el instalador informa del error.

<a id="aceleracion"></a>
## ⚡ Aceleración: NVIDIA CUDA, Apple MPS o CPU

| Sistema | Acelerador | Requisitos |
|---|---|---|
| Windows x64 y Linux x86_64 | GPU NVIDIA (CUDA) | GPU Maxwell (5.0) o posterior y driver con CUDA 12 o superior (R525+). Las RTX 50 (Blackwell) necesitan CUDA 12.8+ (R570+); se recomienda R595+ para PyTorch con CUDA 13.2. |
| macOS con Apple Silicon | GPU de Apple (MPS) | macOS 15 o posterior, requisito de las versiones actuales de PyTorch. |
| macOS Intel | CPU | PyTorch ya no publica versiones recientes para Mac Intel (la última es 2.2.2). |
| Cualquier sistema | CPU | Siempre disponible como alternativa. |

Los instaladores no configuran GPU AMD ni Intel; en esos equipos se usa la CPU.

**Instalación.** `install.sh` e `install.ps1` leen la GPU con `nvidia-smi`
(capacidad de cómputo y driver). La versión CUDA máxima del driver se toma de la
cabecera (`CUDA Version: 12.4` en drivers clásicos y `CUDA UMD Version: 13.5`
junto a `KMD Version` en los recientes), de `nvidia-smi -q` o, como respaldo, de
la rama del driver según las tablas de NVIDIA. Con eso eligen la rueda de PyTorch
según la [matriz oficial](https://github.com/pytorch/pytorch/blob/main/RELEASE.md):

| Rueda | PyTorch | GPU | Driver |
|---|---|---|---|
| `cu132` | 2.15-2.16 (estable) | Turing (7.5) a Blackwell | CUDA 13.2+ (R595+) |
| `cu130` | hasta 2.14 | Turing (7.5) a Blackwell | CUDA 13.0-13.1 (R580+) |
| `cu128` | hasta 2.11 | Blackwell | CUDA 12.8-12.9 (R570+) |
| `cu126` | hasta 2.14 | Maxwell (5.0) a Hopper; CUDA 13 ya no admite Maxwell, Pascal ni Volta | CUDA 12.x (R525+) |

Nunca se instala una rueda con una versión CUDA mayor que la del driver. Tras
instalar, se ejecuta una prueba real en la GPU (`python -m transcribe.device
--check`). Si falla, o si no hay rueda CUDA para ese Python, se instala la rueda
de CPU y el resumen indica el motivo. `torchaudio` ya no se instala: la
aplicación no lo usa y no se publica para `cu132`. En macOS se instala PyTorch
desde PyPI y, después de instalar Whisper, se comprueba también Whisper en MPS.

**Ejecución.** `transcribe/device.py` elige el dispositivo al arrancar a partir de
`WHISPER_DEVICE`: `auto` (lo que escribe el instalador en `.env`) prueba CUDA y
luego MPS; `gpu` hace lo mismo, pero avisa si acaba en CPU; `cpu` fuerza la CPU
(`bash install.sh --cpu --compile` instala igual que `INSTALAR.sh`, pero sin
GPU). Por compatibilidad también se aceptan `cuda`, `cuda:N` y `mps`, que
también se comprueban. El acelerador se prueba con tensores
reales, una multiplicación y una sincronización; en MPS se ejecuta además un
Whisper diminuto con pesos aleatorios, sin descargas. Si algo falla, la
aplicación usa la CPU y deja un aviso en `app.log` con la acción recomendada,
también cuando hay una GPU NVIDIA y PyTorch se instaló solo para CPU.

**Comprobar y recuperar la GPU.** Con el entorno virtual del proyecto:

```bash
venv/bin/python -m transcribe.device          # Windows: venv\Scripts\python -m transcribe.device
venv/bin/python -m transcribe.device --json   # el mismo informe en JSON
venv/bin/python -m transcribe.device --smoke  # prueba de humo opcional (no se ejecuta en CI)
```

El informe muestra el dispositivo efectivo, el motivo, los avisos, PyTorch y su
compilación (CUDA o solo CPU), el driver NVIDIA y la versión CUDA que admite. La
prueba de humo multiplica matrices en el dispositivo y en CPU, muestra la memoria
usada en la GPU y ejecuta Whisper diminuto. Termina con código 0 si la GPU se usa
(o si se eligió `cpu`), con 1 si se acaba en CPU y con 2 si la prueba falla.
Si la GPU no se usa, actualiza el driver y vuelve a ejecutar `INSTALAR.sh` o
`INSTALAR.bat`: se reinstalará la versión de PyTorch adecuada. En `install.log`
verás la línea `CUDA max (driver)` y el resultado de la verificación.

<a id="modelos"></a>
## 🧠 Modelos Whisper disponibles

Se ofrecen `tiny`, `base`, `small`, `medium` y `large` (Whisper large-v3).
Los modelos más grandes suelen requerir más memoria y tardar más; la precisión
depende del idioma y del audio. Los perfiles de la interfaz son orientativos,
no una garantía de velocidad ni calidad para un equipo determinado.

<a id="archivos"></a>
## 📁 Archivos y privacidad

| Sistema | Directorio de datos |
|---|---|
| Windows | `%APPDATA%\TranscriptorIA` |
| macOS | `~/Library/Application Support/TranscriptorIA` |
| Linux | `~/.local/share/TranscriptorIA` |

Dentro se encuentran `user_config.json`, `app.log`, `Transcripciones/`,
`web_uploads/`, `correction_models/` y la caché `models/whisper/`. Las cargas
temporales se limpian al finalizar los trabajos o cerrar correctamente; una
interrupción forzosa puede impedirlo. El instalador escribe `install.log` en el
proyecto y, en Linux/macOS, indica una ruta alternativa si no puede hacerlo.
El navegador puede guardar copias adicionales en su carpeta de descargas.

<a id="requisitos"></a>
## ✅ Requisitos

- Los artefactos nativos del workflow cubren Windows x64, macOS Intel/Apple
  Silicon y Linux x86_64; Linux necesita glibc 2.35 o posterior.
- Los artefactos de `packaging/build_native.py` incluyen Python, la interfaz,
  FFmpeg y ffprobe; los modelos se descargan por separado.
- Para ejecutar desde fuentes hacen falta las dependencias Python, FFmpeg y
  ffprobe. Para compilar la interfaz hacen falta Node.js/npm compatibles.
- CPU compatible o GPU NVIDIA/CUDA compatible. La memoria y el disco necesarios
  dependen de los modelos, del audio y de la compilación; el corrector 7B puede
  superar los 30 GB de RAM al cargarse en CPU.

---

<a id="problemas"></a>
## 🛠️ Solución de problemas para desarrolladores

- **FFmpeg/ffprobe no encontrados:** comprueba ambos binarios y su disponibilidad
  en `PATH` o en los recursos locales. Revisa `app.log` e `install.log`.
- **Modelo ausente:** Whisper se descarga en el primer uso; en el caso del
  corrector, pulsa «Descargar modelo» en Configuración. Comprueba red y disco.
- **Interfaz ausente:** compila `frontend/` con `npm ci` y `npm run build`.
- **Compilación fallida:** revisa el registro y las dependencias de
  `packaging/requirements-build.txt`; los instaladores también ofrecen
  `-CompileOnly` / `--compile-only` y `-Clean` / `--clean`.

Los desinstaladores pueden borrar el directorio de datos, incluidas las
transcripciones. Haz una copia antes de usarlos; no es necesario borrar todos
los modelos para diagnosticar un modelo concreto.

### 🧪 Pruebas

Con el entorno del proyecto preparado:

```bash
python -m unittest discover -s tests -v
```

Los scripts de pruebas específicos de instaladores se encuentran en `tests/`.

---

<a id="rendimiento"></a>
## 📊 Rendimiento y garantías de salida

- Se ha retirado «Modo rápido»: no tenía una implementación real. Al abrir una
  configuración antigua se conserva el resto de ajustes, se elimina esa opción y,
  si estaba activa, se muestra un aviso en la interfaz.
- Un fallo de inferencia se comunica como error; nunca se sustituye el modelo
  elegido por `base` sin autorización.
- SRT/VTT requieren segmentos con tiempos reales, finitos y ordenados. Si faltan,
  se muestra un error: no se inventan subtítulos de un segundo. TXT sigue disponible.
- Pausa y cancelación actúan en puntos de control, no interrumpen una llamada de
  inferencia en curso. Segmentar permite más puntos de control, pero no garantiza
  acelerar y puede perder contexto entre bloques.
- La cola conserva un solo modelo compatible (motor, nombre, dispositivo,
  precisión), sin caché global. Se libera al vaciar/cerrar la cola o cancelar/fallar
  un trabajo; cambiar la clave obliga a cargar de nuevo. La configuración sigue
  leyéndose al empezar cada trabajo. Objetivo verificable: una carga para dos
  trabajos compatibles, no un porcentaje de aceleración garantizado.
- Perfiles provisionales: **Rápido** = `tiny`, beam 1; **Equilibrado** = `small`,
  beam 5; **Calidad** = `medium`, beam 5; todos con temperatura 0.
  Rápido puede perder precisión; Calidad exige más memoria y no garantiza mejores
  resultados. **Personalizado** conserva los controles avanzados. Ningún perfil
  modifica idioma, formato, estilo ni segmentación. Los ajustes antiguos solo se
  asignan a un perfil si modelo, beam y temperatura coinciden exactamente;
  en otro caso pasan a Personalizado sin perder valores.

### 🔬 Benchmark local reproducible

Desde la raíz del proyecto, con sus dependencias instaladas y FFmpeg disponible:

```bash
# Opcional: corpus sintético de prueba; requiere espeak-ng.
python -m benchmarks.run build-synthetic --output /tmp/transcriptor-bench/corpus

# Preparación explícita con red: descarga y carga se registran por separado.
# No borra ni fuerza el enfriamiento de las cachés del usuario.
python -m benchmarks.run prepare --backend whisper --model tiny \
  --download-dir /tmp/transcriptor-bench/models/whisper \
  --report /tmp/transcriptor-bench/prepare-whisper.json

# Medición offline: solo acepta pesos locales existentes.
python -m benchmarks.run run --backend whisper \
  --model /tmp/transcriptor-bench/models/whisper/tiny.pt \
  --manifest /tmp/transcriptor-bench/corpus/manifest.json \
  --output /tmp/transcriptor-bench/transcripts/whisper \
  --report /tmp/transcriptor-bench/whisper.json \
  --repetitions 3 --mode both --language-mode both --threads 1 \
  --beam-size 5 --temperature 0
```

El generador produce clips ES/EN de 20 y 120 segundos con voces alternadas,
silencios y ruido determinista. Registra procedencia, licencia, versión de eSpeak,
referencias y SHA-256. **Es una prueba sintética del procedimiento, no una
validación de calidad con voz natural revisada por personas.** Para evaluar
calidad real, sustituye el manifiesto por audios autorizados con referencias de
texto, idioma y tiempos revisadas; `python -m benchmarks.run --help` describe
el esquema. Nunca añadas grabaciones privadas al repositorio.

El JSON conserva resultados por clip/repetición, hardware, versiones, hilos,
parámetros, mediana, MAD y extremos. Separa carga, decodificación/preparación,
inferencia y escritura; incluye RTF, memoria máxima disponible y controles de
texto (WER/CER), idioma y tiempos. `cold` significa **proceso nuevo**, no caché
de disco fría; `resident` conserva el modelo entre trabajos. Se comparan idioma
explícito y autodetección; forzar un idioma no demuestra detección correcta.
Los tiempos del benchmark no son los porcentajes ni las ETA estimadas de la UI.
El arnés mide su propia cola/escritura, no el empaquetado ni todos los costes de
la interfaz; estas comprobaciones siguen necesitando pruebas aparte.
La política del informe aclara que la carga en un proceso nuevo incluye
importación e inicialización del backend, no solo lectura de pesos. El MAE
temporal por índice es diagnóstico, no una alineación validada: no permite
aceptar por sí solo la calidad de timestamps de otro motor.

### 🧪 Evaluación opcional de faster-whisper

OpenAI Whisper sigue siendo el único backend de la aplicación. En un entorno
de evaluación separado que tenga `faster-whisper`, prepara pesos equivalentes:

```bash
python -m benchmarks.run prepare --backend faster-whisper --model tiny \
  --download-dir /tmp/transcriptor-bench/models/faster \
  --report /tmp/transcriptor-bench/prepare-faster.json

python -m benchmarks.run run --backend faster-whisper \
  --model /tmp/transcriptor-bench/models/faster \
  --manifest /tmp/transcriptor-bench/corpus/manifest.json \
  --output /tmp/transcriptor-bench/transcripts/faster-float32 \
  --report /tmp/transcriptor-bench/faster-float32.json \
  --compute-type float32 --repetitions 3 --mode both --language-mode both \
  --threads 1 --beam-size 5 --temperature 0
```

Repite el último comando con `--compute-type int8` y rutas de salida/informe
distintas. Usa el mismo manifiesto, modelo equivalente, hilos y parámetros para
ambos motores; el generador de segmentos de faster-whisper se consume dentro
del intervalo de inferencia. No mezcles la comparación base con VAD o batching.
Las descargas y dependencias nativas no forman parte del funcionamiento offline
posterior ni se añaden al instalador de la aplicación por esta evaluación.

Los umbrales del comentario de la issue son **propuestos**, no resultados:
al menos 20 % de mejora de mediana CPU, aumento de WER agregada no superior a
2 puntos porcentuales, sin idiomas incorrectos y con tolerancia temporal acordada.
Revisa también cada clip, los casos sin correspondencia temporal, RAM y tamaño
del entorno/modelo. Una media no debe ocultar regresiones. No se autoriza un
cambio de backend ni se consideran definitivos los presets sin esas mediciones;
CUDA y el ejecutable multiplataforma requieren validación separada.

**Estado de la evaluación (2026-12-08):** el registro auditable está en
[`benchmarks/evaluation.json`](benchmarks/evaluation.json), con entorno,
comandos, hashes del corpus generado y errores observados. Se instaló
faster-whisper 1.2.1 únicamente en el entorno temporal de evaluación y se
comprobó el soporte CPU `float32`/`int8` de CTranslate2. Las descargas de pesos
de ambos motores fallaron por DNS y no había copias locales. **No se ha medido
inferencia ni demostrado una mejora de latencia o calidad.** Para completar
la línea base y la comparación hacen falta los pesos y un corpus autorizado
de voz natural con referencias revisadas. Tampoco se ha validado aquí el
ejecutable empaquetado. No debe interpretarse este registro como cumplimiento
de esas validaciones pendientes.

<a id="enlaces"></a>
## 🔗 Enlaces útiles

- **Manual de Usuario**: [LEEME.md](LEEME.md) - Documentación para usuarios finales
- **Instalación/compilación Windows**: [install.ps1](install.ps1) / [INSTALAR.bat](INSTALAR.bat)
- **Instalación/compilación Linux/macOS**: [install.sh](install.sh) / [INSTALAR.sh](INSTALAR.sh)
- **Desinstalación Windows**: [uninstall.ps1](uninstall.ps1) / [DESINSTALAR.bat](DESINSTALAR.bat)
- **Desinstalación Linux/macOS**: [uninstall.sh](uninstall.sh) / [DESINSTALAR.sh](DESINSTALAR.sh)

---

## 📄 Licencia

Este proyecto usa dependencias OSS (Whisper, PyTorch, FFmpeg, PyInstaller).  
Revisa las licencias de cada dependencia según su repositorio oficial.

---

## 🙏 Agradecimientos

- **[OpenAI Whisper](https://github.com/openai/whisper)** - Increíble modelo de transcripción
- **[PyTorch](https://pytorch.org/)** - Framework de machine learning
- **[FFmpeg](https://ffmpeg.org/)** - Procesamiento multimedia
- **[PyInstaller](https://pyinstaller.org/)** - Empaquetado de ejecutables Python
- **Comunidad Open Source** - Por todas las librerías utilizadas

---

**💡 Tip**: Si eres usuario final y no desarrollador, lee [LEEME.md](LEEME.md) en su lugar.
