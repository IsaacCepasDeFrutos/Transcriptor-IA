# Guía de Compilación - Transcriptor IA

## Compilar la Aplicación a Ejecutable

### Método 1: Doble Click (Más Fácil)
1. Hacer doble click en `COMPILAR.bat`
2. Esperar a que termine la compilación
3. El ejecutable estará en `dist\TranscriptorIA\`

### Método 2: PowerShell (Más Opciones)

#### Compilación Básica
```powershell
.\compile.ps1
```

Genera un directorio con el ejecutable y todas sus dependencias.

#### Compilación en un Solo Archivo
```powershell
.\compile.ps1 -OneFile
```

Genera un solo archivo `.exe` (más lento al iniciar, más fácil de distribuir).

#### Compilación con Consola Debug
```powershell
.\compile.ps1 -Console
```

Muestra una consola para ver mensajes de debug y errores.

#### Limpiar y Compilar
```powershell
.\compile.ps1 -Clean
```

Elimina compilaciones anteriores antes de compilar.

#### Combinación de Opciones
```powershell
.\compile.ps1 -OneFile -Console -Clean
```

## Tipos de Compilación

### One-Directory (Por Defecto)
- **Ventajas:**
  - Inicia más rápido
  - Más fácil de depurar
  - Ocupa menos espacio comprimido
- **Desventajas:**
  - Múltiples archivos en carpeta
  - Más difícil de distribuir

### One-File
- **Ventajas:**
  - Un solo archivo ejecutable
  - Fácil de distribuir
  - Más profesional
- **Desventajas:**
  - Inicia más lento (descomprime en temp)
  - Ocupamás espacio

## Requisitos

1. Proyecto instalado con `install.ps1`
2. Entorno virtual activo
3. PyInstaller (se instala automáticamente)

## Tamaño del Ejecutable

El ejecutable incluye:
- Python runtime
- PyTorch CPU (~110 MB)
- Whisper
- FFmpeg
- Todas las dependencias

**Tamaño estimado:**
- One-Directory: ~500-600 MB
- One-File: ~400-500 MB (comprimido internamente)

## Distribución

### Para distribuir la aplicación:

1. **One-Directory:**
   - Comprime la carpeta `dist\TranscriptorIA\`
   - Envía el archivo ZIP
   - El usuario descomprime y ejecuta `TranscriptorIA.exe`

2. **One-File:**
   - Copia `dist\TranscriptorIA.exe`
   - Envía el archivo directamente
   - El usuario solo ejecuta el `.exe`

### Notas Importantes:
- Los modelos Whisper se descargan en el primer uso (~150 MB para 'small')
- FFmpeg está incluido en el ejecutable
- La configuración se guarda en `%APPDATA%\TranscriptorIA\`

## Solución de Problemas

### Error: "PyInstaller no encontrado"
El script lo instala automáticamente. Si falla:
```powershell
pip install pyinstaller
```

### Error: "No se encontró el entorno virtual"
Ejecuta primero:
```powershell
.\install.ps1
```

### El ejecutable no inicia
Compila con consola para ver errores:
```powershell
.\compile.ps1 -Console
```

### Antivirus bloquea el ejecutable
Los ejecutables de PyInstaller pueden ser marcados como falsos positivos. Añade una excepción en tu antivirus.

## Logs

- `compile.log` - Log detallado de la compilación
- `build/` - Archivos temporales de compilación
- `dist/` - Ejecutable final

## Personalización

### Agregar Icono
1. Crea o descarga un archivo `icon.ico`
2. Colócalo en la raíz del proyecto
3. El script lo detectará automáticamente

### Modificar Nombre
Edita `compile.ps1` y cambia:
```powershell
$appName = "TranscriptorIA"
```

### Excluir/Incluir Módulos
Edita las listas `$hiddenImports` y `$excludeModules` en `compile.ps1`
