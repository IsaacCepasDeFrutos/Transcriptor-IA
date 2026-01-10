# Transcriptor IA

Aplicación de escritorio para transcribir archivos de audio y video usando OpenAI Whisper con soporte para CPU y GPU NVIDIA.

## 🚀 Características

- **Transcripción Local**: Usa OpenAI Whisper para transcribir sin enviar datos a la nube
- **Múltiples Formatos**: Soporta audio (MP3, WAV, FLAC, etc.) y video (MP4, MOV, etc.)
- **Procesamiento por Lotes**: Arrastra una carpeta completa para procesar todos los archivos
- **Segmentación Inteligente**: Divide archivos largos en segmentos para mejor rendimiento
- **Múltiples Formatos de Salida**: TXT, SRT, VTT, DOCX, ODT
- **Interfaz Moderna**: GUI intuitiva con seguimiento de progreso y ETA
- **Auto-detección de Hardware**: Selecciona automáticamente CPU o GPU según disponibilidad

## 📁 Estructura del Proyecto

```
Transcriptor-IA/
├── main.py                 # Punto de entrada de la aplicación
├── app_config.py          # Configuración central y rutas
├── install.ps1            # Script de instalación automática
├── uninstall.ps1          # Script de desinstalación
├── compile.ps1            # Script de compilación a .exe
├── COMPILAR.bat          # Ejecutable para compilar con doble click
├── transcribe/           # Lógica de transcripción
│   ├── job.py           # Modelo de trabajos de transcripción
│   ├── worker.py        # Worker thread para procesamiento
│   ├── whisper_local.py # Interfaz con Whisper
│   └── settings.py      # Configuraciones de transcripción
├── ui/                   # Interfaz de usuario
│   ├── main_tk.py       # GUI principal en Tkinter
│   └── event_bus.py     # Sistema de eventos
└── ffmpeg/              # FFmpeg portable (descargado por installer)
```

## 🔧 Instalación para Desarrollo

### Requisitos
- Windows 10/11
- Python 3.8 - 3.12
- PowerShell 5.1+
- 4+ GB RAM
- 2+ GB espacio en disco

### Instalación Automática

```powershell
.\install.ps1
```

El script:
1. Detecta tu hardware (GPU/CPU)
2. Crea entorno virtual
3. Instala dependencias apropiadas (PyTorch CPU o CUDA)
4. Descarga FFmpeg portable
5. Configura el modelo Whisper óptimo para tu hardware

### Instalación Manual

```powershell
# Crear entorno virtual
python -m venv venv
.\venv\Scripts\Activate.ps1

# Instalar dependencias
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install openai-whisper pydub numpy tqdm python-dotenv
pip install python-docx odfpy srt ffmpeg-python

# Ejecutar
python main.py
```

## 🎯 Uso

### Desde Código Fuente

```powershell
# Activar entorno virtual
.\venv\Scripts\Activate.ps1

# Ejecutar aplicación
python main.py
```

### Como Ejecutable

1. Compilar: Doble click en `COMPILAR.bat`
2. Ejecutar: `dist\TranscriptorIA\TranscriptorIA.exe`

## ⚙️ Configuración

La aplicación guarda su configuración en:
- **Windows**: `%APPDATA%\TranscriptorIA\user_config.json`
- **Modelos**: `%APPDATA%\TranscriptorIA\models\`
- **Logs**: `%APPDATA%\TranscriptorIA\temp\`

### Modelos Whisper Disponibles

| Modelo | Tamaño | RAM Requerida | Velocidad | Calidad |
|--------|---------|---------------|-----------|---------|
| tiny   | ~75 MB  | 1 GB          | Muy rápido| Básica  |
| base   | ~145 MB | 1 GB          | Rápido    | Buena   |
| small  | ~490 MB | 2 GB          | Medio     | Muy buena |
| medium | ~1.5 GB | 5 GB          | Lento     | Excelente |
| large  | ~3 GB   | 10 GB         | Muy lento | Máxima  |

**Recomendado para CPU**: `small`  
**Recomendado para GPU**: `medium` o `large`

## 🔨 Desarrollo

### Arquitectura

```
┌─────────────┐
│   main.py   │  → Punto de entrada
└──────┬──────┘
       │
       ├──────────────────┐
       │                  │
┌──────▼──────┐    ┌─────▼──────┐
│ app_config  │    │ ui/main_tk │  → Interfaz Tkinter
└─────────────┘    └─────┬──────┘
                         │
                         ├─────────────────┐
                         │                 │
                   ┌─────▼──────┐   ┌─────▼─────────┐
                   │ event_bus  │   │ transcribe/*  │  → Lógica
                   └────────────┘   └───────────────┘
```

### Sistema de Rutas

El proyecto usa un sistema robusto de rutas que funciona tanto en desarrollo como en ejecutable:

```python
from app_config import get_base_path, get_user_data_dir, get_resource_path, get_temp_dir

# Ruta base de la app (donde está el .exe o main.py)
base = get_base_path()

# Ruta de datos de usuario (%APPDATA%\TranscriptorIA)
user_data = get_user_data_dir()

# Ruta a recursos empaquetados
resource = get_resource_path("ffmpeg")

# Ruta para temporales
temp = get_temp_dir()
```

### Agregar Nuevas Funcionalidades

1. **Nuevo formato de salida**: Editar `transcribe/settings.py` y `transcribe/worker.py`
2. **Nueva opción de UI**: Editar `ui/main_tk.py` → `ConfigDialog`
3. **Nuevo procesador**: Crear worker en `transcribe/` y registrar en `event_bus`

## 📦 Compilación

Ver [README_COMPILACION.md](README_COMPILACION.md) para detalles completos.

### Compilación Rápida

```powershell
# Método 1: Doble click
COMPILAR.bat

# Método 2: PowerShell
.\compile.ps1

# Con opciones
.\compile.ps1 -OneFile -Console -Clean
```

## 🧪 Testing

### Probar Instalación Limpia

```powershell
# Desinstalar completamente
.\uninstall.ps1

# Reinstalar
.\install.ps1

# Probar aplicación
python main.py
```

### Probar Ejecutable

```powershell
# Compilar
.\compile.ps1

# Ejecutar desde dist
.\dist\TranscriptorIA\TranscriptorIA.exe
```

## 🐛 Solución de Problemas

### Error: "FFmpeg no encontrado"

El instalador descarga FFmpeg automáticamente. Si falla:

```powershell
# Reinstalar FFmpeg
Remove-Item -Recurse -Force ffmpeg
.\install.ps1
```

### Error: "Modelo no encontrado"

Los modelos se descargan en el primer uso. Si falla:

```powershell
# Limpiar cache y reintentar
Remove-Item -Recurse -Force $env:APPDATA\TranscriptorIA\models
```

### Antivirus Bloquea el .exe

PyInstaller puede generar falsos positivos. Añade una excepción:
1. Windows Defender → Seguridad de Windows → Protección antivirus
2. Exclusiones → Agregar carpeta → `dist\TranscriptorIA`

### Error de Importación en .exe

Si falta un módulo en el ejecutable:

```powershell
# Editar compile.ps1 y agregar a $hiddenImports
$hiddenImports = @(
    # ... módulos existentes ...
    "tu_modulo_aqui"
)

# Recompilar
.\compile.ps1 -Clean
```

## 📝 Logs

- **Instalación**: `install.log`
- **Compilación**: `compile.log`
- **Aplicación**: `%APPDATA%\TranscriptorIA\temp\`

## 🤝 Contribuir

1. Fork el proyecto
2. Crea una rama para tu feature (`git checkout -b feature/AmazingFeature`)
3. Commit tus cambios (`git commit -m 'Add: AmazingFeature'`)
4. Push a la rama (`git push origin feature/AmazingFeature`)
5. Abre un Pull Request

## 📄 Licencia

Este proyecto es de código abierto bajo licencia MIT.

## 🙏 Agradecimientos

- [OpenAI Whisper](https://github.com/openai/whisper) - Modelo de transcripción
- [PyTorch](https://pytorch.org/) - Framework de ML
- [FFmpeg](https://ffmpeg.org/) - Procesamiento de audio/video
- [PyInstaller](https://pyinstaller.org/) - Empaquetado de Python

## 📧 Soporte

Si encuentras algún problema:
1. Revisa los logs
2. Consulta la sección de Solución de Problemas
3. Abre un issue en GitHub con:
   - Descripción del problema
   - Sistema operativo y versión de Python
   - Logs relevantes
   - Pasos para reproducir
