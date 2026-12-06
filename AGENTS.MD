# AGENTS.MD - Guía de Desarrollo con IA para Transcriptor IA

## Visión General del Proyecto

Transcriptor IA es una aplicación de transcripción local que utiliza el modelo Whisper de OpenAI para convertir archivos de audio y video en texto. La aplicación está diseñada para funcionar completamente offline, manteniendo la privacidad del usuario al procesar todo localmente sin enviar datos a internet.

## Agentes Específicos para Desarrollo

### 1. **Agent de Análisis de Código (Code Analyst Agent)**
- **Propósito**: Analizar el código existente y comprender las estructuras complejas
- **Funciones**:
  - Revisión profunda del flujo de datos entre componentes
  - Identificación de patrones de diseño utilizados
  - Análisis de dependencias y módulos
  - Evaluación de buenas prácticas implementadas

### 2. **Agent de Documentación (Documentation Agent)**
- **Propósito**: Generar documentación técnica y guías de desarrollo
- **Funciones**:
  - Crear documentación del código en formato Markdown
  - Generar README.md actualizados con información sobre el proyecto
  - Documentar la arquitectura del sistema
  - Crear guías de uso para desarrolladores

### 3. **Agent de Pruebas y Validación (Testing Agent)**
- **Propósito**: Garantizar calidad del código mediante pruebas automatizadas
- **Funciones**:
  - Generar casos de prueba para componentes críticos
  - Validar el comportamiento del sistema con diferentes entradas
  - Verificar compatibilidad entre plataformas
  - Crear scripts de validación de transcripciones

### 4. **Agent de Optimización (Optimization Agent)**
- **Propósito**: Mejorar el rendimiento y eficiencia del sistema
- **Funciones**:
  - Optimizar el uso de recursos (CPU/GPU)
  - Identificar cuellos de botella en procesamiento
  - Sugerir mejoras en manejo de hilos
  - Optimizar tiempos de transcripción

### 5. **Agent de Seguridad y Privacidad (Security Agent)**
- **Propósito**: Garantizar la privacidad del usuario y seguridad del sistema
- **Funciones**:
  - Revisar que no se envíen datos a servidores externos
  - Validar manejo adecuado de archivos temporales
  - Verificar protección de información sensible
  - Evaluar cumplimiento con estándares de privacidad

### 6. **Agent de Despliegue y Empaquetado (Deployment Agent)**
- **Propósito**: Facilitar el proceso de compilación y distribución
- **Funciones**:
  - Configurar scripts de instalación para diferentes plataformas
  - Generar archivos de empaquetado PyInstaller
  - Crear scripts de desinstalación
  - Validar compatibilidad con diferentes versiones de Python

## Estrategias de Desarrollo

### A. Desarrollo Modular
- Mantener separación clara entre la interfaz gráfica y el motor de transcripción
- Utilizar patrones de diseño como Observer para comunicación entre componentes
- Implementar sistema de eventos para notificaciones de progreso

### B. Soporte Multiplataforma
- Configurar correctamente rutas de archivos según el sistema operativo
- Manejar diferencias en ejecución de comandos entre plataformas
- Verificar compatibilidad con diferentes versiones de FFmpeg

### C. Gestión de Recursos
- Optimizar uso de memoria durante procesamiento de audio
- Manejo eficiente de hilos para evitar bloqueo de la interfaz
- Implementar sistema de checkpoints para reanudación de trabajos

### D. Interfaz de Usuario
- Diseño intuitivo con feedback visual durante el proceso
- Soporte para drag & drop de archivos
- Sistema de configuración flexible para usuarios

## Proceso de Desarrollo Recomendado

1. **Análisis inicial**: Revisar estructura del proyecto y componentes existentes
2. **Diseño modular**: Definir interfaces claras entre módulos
3. **Implementación incremental**: Desarrollar funcionalidades paso a paso
4. **Pruebas continuas**: Validar cada componente durante el desarrollo
5. **Optimización**: Mejorar rendimiento y eficiencia del sistema
6. **Documentación**: Mantener documentación actualizada en todo momento

## Herramientas Específicas para Desarrollo con IA

### Para Análisis de Código:
- `code_analyzer` - Para análisis profundo de estructuras de código
- `dependency_mapper` - Para mapeo de dependencias entre componentes
- `pattern_identifier` - Para identificar patrones de diseño utilizados

### Para Generación de Documentación:
- `doc_generator` - Para generar documentación técnica
- `readme_creator` - Para crear archivos README actualizados
- `api_documenter` - Para documentar interfaces de componentes

### Para Pruebas:
- `test_case_generator` - Para generar casos de prueba automáticos
- `validation_runner` - Para ejecutar validaciones del sistema
- `performance_analyzer` - Para análisis de rendimiento

### Para Optimización:
- `resource_optimizer` - Para optimizar uso de recursos
- `code_profiler` - Para identificar cuellos de botella
- `memory_manager` - Para gestión eficiente de memoria

## Consideraciones Específicas para Transcriptor IA

1. **Integración con Whisper**: Mantener compatibilidad con diferentes modelos de Whisper
2. **Soporte FFmpeg**: Garantizar correcta configuración del entorno multimedia
3. **Procesamiento en segundo fondo**: Evitar bloqueo de UI durante transcripciones
4. **Manejo de errores**: Sistema robusto de manejo de excepciones y notificaciones
5. **Privacidad**: Verificar que todo procesamiento sea completamente local

## Conclusión

Este marco de agentes proporciona una base sólida para el desarrollo con IA del proyecto Transcriptor IA, garantizando un enfoque estructurado, modular y eficiente que se adapte a las necesidades específicas del sistema de transcripción local offline.