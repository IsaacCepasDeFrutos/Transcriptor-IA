# 📁 Estructura de Archivos - Transcriptor IA

## 🎯 Archivos para Usuarios

### Para Instalar
- **`INSTALAR.bat`** ⭐ - Doble click para instalar todo automáticamente

### Para Ejecutar
- **`Transcriptor IA.lnk`** ⭐ - Acceso directo creado después de instalar
- **`EJECUTAR.bat`** - Alternativa para ejecutar la aplicación

### Documentación
- **`LEEME.md`** ⭐ - Manual de usuario (léelo primero)
- **`GUIA_RAPIDA.md`** - Guía rápida de comandos

---

## 🔧 Archivos para Desarrolladores

### Scripts de Instalación
- **`install.ps1`** - Script principal (instalación + compilación)
- **`uninstall.ps1`** - Desinstalador para testing

### Código Fuente
- **`main.py`** - Punto de entrada de la aplicación
- **`app_config.py`** - Configuración central

### Carpetas de Código
- **`ui/`** - Interfaz gráfica (Tkinter)
  - `main_tk.py` - Ventana principal
  - `event_bus.py` - Sistema de eventos

- **`transcribe/`** - Motor de transcripción
  - `whisper_local.py` - Interfaz con Whisper
  - `worker.py` - Thread de transcripción
  - `settings.py` - Configuración
  - `job.py` - Modelo de trabajos

### Documentación Técnica
- **`README.md`** - Documentación para desarrolladores
- **`README_OLD.md`** - Versión anterior del README

### Archivos Obsoletos
- **`compile_deprecated.ps1`** - Script antiguo de compilación (no usar)

---

## 📂 Carpetas Generadas

### Durante Desarrollo
- **`venv/`** - Entorno virtual de Python (creado por install.ps1)
- **`ffmpeg/`** - FFmpeg binaries (descargado automáticamente)

### Durante Compilación
- **`dist/`** - Ejecutable compilado
  - `TranscriptorIA/` - Carpeta con el .exe y dependencias
  - `TranscriptorIA.exe` - Ejecutable único (si se usa -OneFile)
- **`build/`** - Archivos temporales de compilación
- **`*.spec`** - Archivo de configuración de PyInstaller

### Datos de Usuario
Almacenados en: `%APPDATA%\TranscriptorIA\`
- `user_config.json` - Configuración del usuario
- `models/` - Modelos de Whisper descargados
- `temp/` - Archivos temporales
- `logs/` - Logs de la aplicación

---

## 🗂️ Mapa Visual

```
Transcriptor-IA/
│
├── 📄 LEEME.md                    ⭐ LEER PRIMERO (usuarios)
├── 📄 README.md                   ⭐ LEER PRIMERO (desarrolladores)
├── 📄 GUIA_RAPIDA.md              Referencia rápida
│
├── 🔨 INSTALAR.bat                ⭐ INSTALAR TODO (doble click)
├── ▶️  EJECUTAR.bat                Ejecutar aplicación
├── 🔗 Transcriptor IA.lnk         Acceso directo (creado al instalar)
│
├── ⚙️  install.ps1                 Script principal de instalación
├── ⚙️  uninstall.ps1               Desinstalador
├── ⚙️  compile_deprecated.ps1     (obsoleto - no usar)
│
├── 🐍 main.py                     Código principal
├── 🐍 app_config.py               Configuración
├── 📋 user_config.json            Config del usuario
│
├── 📁 ui/                         Interfaz gráfica
│   ├── main_tk.py
│   └── event_bus.py
│
├── 📁 transcribe/                 Motor de transcripción
│   ├── whisper_local.py
│   ├── worker.py
│   ├── settings.py
│   └── job.py
│
├── 📁 venv/                       Entorno virtual (generado)
├── 📁 ffmpeg/                     FFmpeg binaries (generado)
├── 📁 dist/                       Ejecutable compilado (generado)
├── 📁 build/                      Archivos temp compilación (generado)
│
└── 📁 %APPDATA%\TranscriptorIA\   Datos de usuario (generado)
    ├── user_config.json
    ├── models/
    ├── temp/
    └── logs/
```

---

## ❓ ¿Qué archivo uso?

### Si eres usuario:
1. **Primera vez**: Doble click en `INSTALAR.bat`
2. **Después**: Doble click en `Transcriptor IA.lnk`
3. **Ayuda**: Lee `LEEME.md`

### Si eres desarrollador:
1. **Instalar**: `.\install.ps1`
2. **Desarrollar**: Modifica código en `ui/` o `transcribe/`
3. **Ejecutar**: `python main.py`
4. **Compilar**: `.\install.ps1 -CompileOnly -Clean`
5. **Ayuda**: Lee `README.md`

---

## 🧹 Limpieza

### Borrar archivos temporales
```powershell
Remove-Item -Path dist,build,*.spec -Recurse -Force
```

### Desinstalar completamente
```powershell
.\uninstall.ps1
```

### Limpiar caché de modelos
```powershell
Remove-Item -Path $env:APPDATA\TranscriptorIA\models -Recurse -Force
```
