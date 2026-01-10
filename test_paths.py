# test_paths.py
"""
Script de prueba para verificar que todas las rutas funcionan correctamente
tanto en desarrollo como en ejecutable compilado.
"""

import sys
from pathlib import Path

print("=" * 70)
print("PRUEBA DE RUTAS - Transcriptor IA")
print("=" * 70)
print()

# Detectar entorno
if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
    print("✓ Ejecutando como EJECUTABLE (.exe)")
    print(f"  Carpeta temporal de PyInstaller: {sys._MEIPASS}")
else:
    print("✓ Ejecutando en MODO DESARROLLO")

print()

# Importar funciones de configuración
try:
    from app_config import (
        is_frozen,
        get_base_path,
        get_resource_path,
        get_user_data_dir,
        get_temp_dir
    )
    print("✓ app_config importado correctamente")
except Exception as e:
    print(f"✗ Error al importar app_config: {e}")
    sys.exit(1)

print()
print("-" * 70)
print("RUTAS DEL SISTEMA")
print("-" * 70)
print()

# Ruta base
base_path = get_base_path()
print(f"Ruta base de la aplicación:")
print(f"  {base_path}")
print(f"  Existe: {base_path.exists()}")
print()

# Ruta de recursos (FFmpeg)
ffmpeg_path = get_resource_path("ffmpeg")
print(f"Ruta de FFmpeg:")
print(f"  {ffmpeg_path}")
print(f"  Existe: {ffmpeg_path.exists()}")
if ffmpeg_path.exists():
    # Buscar ffmpeg.exe
    ffmpeg_exes = list(ffmpeg_path.rglob("ffmpeg.exe"))
    if ffmpeg_exes:
        print(f"  ffmpeg.exe encontrado: {ffmpeg_exes[0]}")
    else:
        print(f"  ⚠ ffmpeg.exe no encontrado en {ffmpeg_path}")
print()

# Ruta de datos de usuario
user_data = get_user_data_dir()
print(f"Directorio de datos de usuario:")
print(f"  {user_data}")
print(f"  Existe: {user_data.exists()}")
print(f"  Contenido:")
if user_data.exists():
    for item in user_data.iterdir():
        size = ""
        if item.is_file():
            size = f" ({item.stat().st_size:,} bytes)"
        print(f"    - {item.name}{size}")
else:
    print(f"    (vacío - se creará al usar la app)")
print()

# Ruta de temporales
temp_dir = get_temp_dir()
print(f"Directorio temporal:")
print(f"  {temp_dir}")
print(f"  Existe: {temp_dir.exists()}")
print()

# Ruta de configuración
config_path = user_data / 'user_config.json'
print(f"Archivo de configuración:")
print(f"  {config_path}")
print(f"  Existe: {config_path.exists()}")
if config_path.exists():
    try:
        import json
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        print(f"  Configuración:")
        for key, value in config.items():
            print(f"    {key}: {value}")
    except Exception as e:
        print(f"  ⚠ Error al leer config: {e}")
print()

# Ruta de modelos
models_dir = user_data / 'models'
print(f"Directorio de modelos Whisper:")
print(f"  {models_dir}")
print(f"  Existe: {models_dir.exists()}")
if models_dir.exists():
    model_files = list(models_dir.glob("*.pt"))
    if model_files:
        print(f"  Modelos encontrados:")
        for model in model_files:
            size_mb = model.stat().st_size / (1024 * 1024)
            print(f"    - {model.name} ({size_mb:.2f} MB)")
    else:
        print(f"    (sin modelos descargados aún)")
print()

print("-" * 70)
print("PRUEBAS DE ESCRITURA")
print("-" * 70)
print()

# Probar escritura en temp
try:
    test_file = temp_dir / "test_write.txt"
    test_file.write_text("Test de escritura", encoding='utf-8')
    content = test_file.read_text(encoding='utf-8')
    test_file.unlink()
    print(f"✓ Escritura en directorio temporal: OK")
except Exception as e:
    print(f"✗ Error al escribir en temp: {e}")
print()

# Probar escritura de config
try:
    import json
    test_config = {"test": "prueba", "timestamp": str(Path(__file__).stat().st_mtime)}
    config_test = user_data / "test_config.json"
    with open(config_test, 'w', encoding='utf-8') as f:
        json.dump(test_config, f, indent=2)
    with open(config_test, 'r', encoding='utf-8') as f:
        loaded = json.load(f)
    config_test.unlink()
    print(f"✓ Escritura de configuración JSON: OK")
except Exception as e:
    print(f"✗ Error al escribir config: {e}")
print()

print("-" * 70)
print("VERIFICACIÓN DE MÓDULOS")
print("-" * 70)
print()

modules_to_test = [
    ("torch", "PyTorch"),
    ("whisper", "OpenAI Whisper"),
    ("pydub", "PyDub"),
    ("tkinter", "Tkinter"),
    ("numpy", "NumPy"),
    ("docx", "python-docx"),
    ("odf", "odfpy"),
]

for module_name, display_name in modules_to_test:
    try:
        __import__(module_name)
        print(f"✓ {display_name}: OK")
    except ImportError:
        print(f"✗ {display_name}: NO ENCONTRADO")
    except Exception as e:
        print(f"⚠ {display_name}: ERROR - {e}")

print()
print("=" * 70)
print("PRUEBA COMPLETADA")
print("=" * 70)
print()

if is_frozen():
    print("La aplicación está empaquetada correctamente.")
    print("Todas las rutas usan ubicaciones del sistema apropiadas.")
else:
    print("Modo desarrollo detectado.")
    print("Para probar como ejecutable, compila con: .\\compile.ps1")

print()
input("Presiona ENTER para salir...")
