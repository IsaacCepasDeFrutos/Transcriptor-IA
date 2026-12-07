# 🎙️ Transcriptor IA

**Transcribe audio y video a texto usando Inteligencia Artificial**

---

## 🚀 Instalación (Solo 2 Pasos)

### Paso 1: Instalar
Haz **doble click** en:
```
📁 INSTALAR.bat
```
Espera 3-5 minutos mientras se instala todo automáticamente.

Si instalas desde el código fuente, instala Node.js 20.19+ (o 22.12+/24+) y npm; el instalador los usa para compilar Angular. La aplicación ya instalada no necesita Node.js.

### Paso 2: Usar
Haz **doble click** en:
```
🔗 Transcriptor IA.lnk
```

**¡Eso es todo!** La aplicación está lista para usar.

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

### 📂 Formatos Soportados

**Audio:** MP3, WAV, M4A, FLAC, OGG, WMA, AAC  
**Video:** MP4, AVI, MKV, MOV, WMV, FLV, WEBM

---

## 📖 Cómo Usar la Aplicación

1. **Abre la aplicación** (doble click en `Transcriptor IA.lnk`)
2. **Selecciona uno o varios archivos** de audio o video en la interfaz local
3. **Configura el modelo, idioma y formato** de la transcripción
4. **Haz click en "Iniciar cola"**
5. **Espera** a que termine (el tiempo depende de la duración del archivo)
6. **Descarga el resultado** desde la fila del trabajo completado

---

## ❓ Preguntas Frecuentes

### ¿Necesito internet?
La transcripción es local. La instalación y la descarga inicial del modelo Whisper sí necesitan internet.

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
- Verifica que hayas ejecutado `INSTALAR.bat` primero
- Si el problema persiste, haz click derecho en `INSTALAR.bat` → "Ejecutar como administrador"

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
