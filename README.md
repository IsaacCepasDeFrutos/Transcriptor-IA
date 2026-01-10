# Transcriptor IA - Documentación para Desarrolladores

**Sistema de transcripción local usando OpenAI Whisper con soporte para CPU y GPU**

> **📖 Para usuarios finales:** Ver [LEEME.md](LEEME.md)

---

## 📐 Arquitectura del Proyecto

### Estructura de Carpetas

```
Transcriptor-IA/
├── main.py                    # Punto de entrada de la aplicación
├── app_config.py              # Configuración central y paths
├── user_config.json           # Configuración del usuario (idioma, modelo, etc.)
│
├── ui/                        # Interfaz gráfica (Tkinter)
│   ├── main_tk.py            # Ventana principal y UI
│   └── event_bus.py          # Sistema de eventos para comunicación
│
├── transcribe/               # Motor de transcripción
│   ├── whisper_local.py     # Interfaz con Whisper
│   ├── worker.py            # Worker thread para transcripciones
│   ├── settings.py          # Configuración de transcripción
│   └── job.py               # Modelo de trabajos
│
├── ffmpeg/                   # FFmpeg binaries (auto-descargado)
│   └── ffmpeg-8.0.1-essentials_build/
│
├── venv/                     # Entorno virtual de Python
├── dist/                     # Ejecutable compilado (después de compilar)
│
├── install.ps1              # Instalador y compilador unificado
├── uninstall.ps1           # Desinstalador para testing
├── INSTALAR.bat            # Wrapper para instalación con doble click
└── EJECUTAR.bat            # Ejecutor simple para usuarios
```

### Flujo de Datos

```
Usuario (UI)
    ↓
Event Bus (ui/event_bus.py)
    ↓
Worker Thread (transcribe/worker.py)
    ↓
Whisper Interface (transcribe/whisper_local.py)
    ↓
OpenAI Whisper Model
    ↓
FFmpeg (conversión de audio/video)
```

---

## 🚀 Instalación para Desarrollo

### Instalación Rápida

```powershell
.\install.ps1
```

### Opciones Avanzadas

### Opciones Avanzadas

#### Opción 1: Ejecutar desde Código Fuente

```powershell
.\venv\Scripts\Activate.ps1
python main.py
```#

### Opción 2: Compilar a Ejecutable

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

## ✨ Características

- ✅ **Transcripción Local**: Sin enviar datos a la nube
- ✅ **Múltiples Formatos**: MP3, WAV, MP4, MOV, FLAC, OGG, M4A, AAC, WMA
- ✅ **Procesamiento por Lotes**: Arrastra carpetas completas
- ✅ **Segmentación Inteligente**: Divide archivos largos automáticamente
- ✅ **Formatos de Salida**: TXT, SRT, VTT, DOCX, ODT
- ✅ **Interfaz Moderna**: GUI intuitiva con progreso en tiempo real
- ✅ **Auto-detección**: Selecciona automáticamente CPU o GPU

## 📦 ¿Qué Hace el Instalador?

1. ✓ Detecta tu hardware (CPU/GPU NVIDIA)
2. ✓ Crea entorno virtual de Python
3. ✓ Instala PyTorch (CPU o CUDA según hardware)
4. ✓ Instala OpenAI Whisper
5. ✓ Descarga FFmpeg portable
6. ✓ Configura el modelo óptimo para tu sistema
7. ✓ Verifica toda la instalación
8. ✓ [OPCIONAL] Compila a ejecutable .exe

## 🎯 Modelos Whisper Disponibles

| Modelo | Tamaño | RAM | Velocidad | Calidad |
|--------|--------|-----|-----------|---------|
| tiny   | 75 MB  | 1 GB | ⚡⚡⚡ | ⭐⭐ |
| base   | 145 MB | 1 GB | ⚡⚡ | ⭐⭐⭐ |
| **small** | **490 MB** | **2 GB** | **⚡** | **⭐⭐⭐⭐** |
| medium | 1.5 GB | 5 GB | 🐌 | ⭐⭐⭐⭐⭐ |
| large  | 3 GB   | 10 GB | 🐌🐌 | ⭐⭐⭐⭐⭐ |

**Recomendado**: `small` para CPU, `medium`/`large` para GPU

## 📁 Ubicación de Archivos

- **Configuración**: `%APPDATA%\TranscriptorIA\user_config.json`
- **Modelos Descargados**: `%APPDATA%\TranscriptorIA\models\`
- **Archivos Temporales**: `%APPDATA%\TranscriptorIA\temp\`
- **Logs**: `install.log`

## � Requisitos del Sistema

- **OS**: Windows 10/11
- **Python**: 3.8 - 3.12
- **PowerShell**: 5.1+
- **RAM**: 4+ GB (8+ GB recomendado)
- **Disco**: 2+ GB espacio libre
- **GPU**: Opcional (NVIDIA con CUDA para modelos grandes)

---

## 🐛 Solución de Problemas para Desarrolladores

### Error: "FFmpeg no encontrado"
```powershell
Remove-Item -Recurse -Force ffmpeg
.\install.ps1
```

### Error: "Modelo no encontrado"
```powershell
Remove-Item -Recurse -Force $env:APPDATA\TranscriptorIA\models
```

### Reinstalación Limpia
```powershell
.\uninstall.ps1
.\install.ps1
```

### Errores de Compilación
```powershell
# Limpiar build y recompilar
.\install.ps1 -CompileOnly -Clean

# Si persiste, reinstalar PyInstaller
pip uninstall pyinstaller
pip install pyinstaller==6.17.0
```

### Antivirus Bloquea el .exe
Los ejecutables de PyInstaller generan falsos positivos. Añade excepción en Windows Defender.

### Depuración de Imports
```powershell
# Verificar imports en ejecutable
.\dist\TranscriptorIA\TranscriptorIA.exe --debug
```

---

## 🔗 Enlaces Útiles

- **Guía Rápida**: [GUIA_RAPIDA.md](GUIA_RAPIDA.md) - Comandos y workflows
- **Manual de Usuario**: [LEEME.md](LEEME.md) - Documentación para usuarios finales
- **Estructura**: [ESTRUCTURA.md](ESTRUCTURA.md) - Mapa de archivos del proyecto
- **Instalador Simple**: [INSTALAR.bat](INSTALAR.bat) - Doble click para instalar
- **Ejecutor Simple**: [EJECUTAR.bat](EJECUTAR.bat) - Doble click para ejecutar

---

## 🤝 Contribuir

### Proceso de Contribución

1. **Fork** el proyecto
2. **Crea una rama** (`git checkout -b feature/MiFeature`)
3. **Commit** cambios (`git commit -m 'feat: agregar MiFeature'`)
4. **Push** (`git push origin feature/MiFeature`)
5. **Abre un Pull Request**

### Convenciones de Commits

- `feat:` Nueva funcionalidad
- `fix:` Corrección de bug
- `docs:` Cambios en documentación
- `style:` Formato de código
- `refactor:` Refactorización
- `test:` Agregar/modificar tests
- `chore:` Tareas de mantenimiento

### Código de Conducta

- Código limpio y documentado
- Seguir PEP 8 para Python
- Comentarios en español
- Tests para nuevas funcionalidades

---

## 📄 Licencia

**MIT License** - Código abierto y libre para uso comercial y personal.

Ver [LICENSE](LICENSE) para más detalles.

---

## 🙏 Agradecimientos

- **[OpenAI Whisper](https://github.com/openai/whisper)** - Increíble modelo de transcripción
- **[PyTorch](https://pytorch.org/)** - Framework de machine learning
- **[FFmpeg](https://ffmpeg.org/)** - Procesamiento multimedia
- **[PyInstaller](https://pyinstaller.org/)** - Empaquetado de ejecutables Python
- **Comunidad Open Source** - Por todas las librerías utilizadas

---

## 📞 Contacto y Soporte

- **Issues**: [GitHub Issues](https://github.com/tu-usuario/Transcriptor-IA/issues)
- **Documentación Usuario**: Ver [LEEME.md](LEEME.md)
- **Guía Rápida**: Ver [GUIA_RAPIDA.md](GUIA_RAPIDA.md)

---

**💡 Tip**: Si eres usuario final y no desarrollador, lee [LEEME.md](LEEME.md) en su lugar.
