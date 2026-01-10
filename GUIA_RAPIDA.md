# Guía Rápida - Transcriptor IA

## 🚀 La Forma Más Fácil

### Instalación Automática (Recomendada)
```
1. Doble click en:  INSTALAR.bat
2. Espera a que termine (3-5 minutos)
3. Doble click en:  Transcriptor IA.lnk
```

¡Listo! La aplicación se instalará, compilará y creará un acceso directo automáticamente.

---

## 🛠️ Instalación Manual (Avanzada)

### 1. Instalar
```powershell
.\install.ps1
```

### 2. Ejecutar
```powershell
# Opción A: Desde código
.\venv\Scripts\Activate.ps1
python main.py

# Opción B: Compilar a .exe
.\install.ps1 -CompileOnly
.\dist\TranscriptorIA\TranscriptorIA.exe
```

## 📋 Comandos Principales

### Instalación

| Comando | Descripción |
|---------|-------------|
| `.\install.ps1` | Instalación completa |
| `.\install.ps1 -Compile` | Instalar + compilar |
| `.\uninstall.ps1` | Desinstalar todo |

### Compilación

| Comando | Descripción |
|---------|-------------|
| `.\install.ps1 -CompileOnly` | Compilar (carpeta con .exe) |
| `.\install.ps1 -CompileOnly -OneFile` | Compilar (un solo .exe) |
| `.\install.ps1 -CompileOnly -Console` | Compilar con consola debug |
| `.\install.ps1 -CompileOnly -Clean` | Limpiar y compilar |

### Pruebas

| Comando | Descripción |
|---------|-------------|
| `python test_paths.py` | Verificar rutas del sistema |
| `python main.py` | Ejecutar aplicación |

## 📁 Archivos Importantes

| Archivo | Propósito |
|---------|-----------|
| `install.ps1` | **PRINCIPAL** - Instala y compila |
| `uninstall.ps1` | Desinstala completamente |
| `main.py` | Ejecuta la aplicación |
| `test_paths.py` | Verifica configuración |
| `README.md` | Este archivo |

## 🎯 Flujo de Trabajo Típico

### Primera Vez
```powershell
# 1. Instalar todo
.\install.ps1

# 2. Probar que funciona
python main.py

# 3. Compilar a .exe
.\install.ps1 -CompileOnly

# 4. Ejecutar el .exe
.\dist\TranscriptorIA\TranscriptorIA.exe
```

### Actualizar Código
```powershell
# 1. Solo recompilar
.\install.ps1 -CompileOnly -Clean

# 2. Ejecutar nueva versión
.\dist\TranscriptorIA\TranscriptorIA.exe
```

### Problemas
```powershell
# Reinstalación limpia
.\uninstall.ps1
.\install.ps1 -Compile
```

## ⚙️ Configuración

Los archivos de configuración están en:
```
%APPDATA%\TranscriptorIA\
├── user_config.json    # Configuración de usuario
├── models\             # Modelos Whisper descargados
└── temp\               # Archivos temporales
```

## 🔍 Ver Logs

```powershell
# Log de instalación
Get-Content install.log -Tail 50

# Log de la aplicación
Get-Content $env:APPDATA\TranscriptorIA\temp\*.log
```

## 💡 Consejos

✅ **Siempre usa** `install.ps1` para instalar o compilar  
✅ **Modelos**: El instalador elige el óptimo para tu CPU/GPU  
✅ **FFmpeg**: Se descarga e incluye automáticamente  
✅ **Ejecutable**: Los archivos se guardan junto al original  

❌ **NO uses** `compile.ps1` (obsoleto)  
❌ **NO uses** `COMPILAR.bat` (obsoleto)  

## 🆘 Ayuda Rápida

**Error al instalar**: Ejecuta como Administrador  
**Error al compilar**: Verifica que `venv\` exista  
**App no inicia**: Revisa `install.log`  
**Falta FFmpeg**: Reinstala con `.\install.ps1`  

---

📖 **Más info**: [README_PROYECTO.md](README_PROYECTO.md)
