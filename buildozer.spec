[app]

# Nombre que se ve en el celular.
title = Marcotti Duplicados

# Nombre del paquete (sin espacios) y dominio (al revés).
package.name = marcottiduplicados
package.domain = com.marcotti

# Carpeta del código fuente (este mismo directorio).
source.dir = .

# Extensiones a incluir en el APK.
source.include_exts = py,png,jpg,jpeg,kv,atlas,ttf

# Archivo principal.
# (buildozer toma main.py por defecto)

version = 2.0

# Dependencias de Python.
# NOTA: PyMuPDF (fitz) NO se incluye porque no compila fácilmente con
# python-for-android. Sin él, la detección de duplicados sigue funcionando
# (incluye PDFs, comparando bytes de la primera página); sólo se pierde el
# preview visual de la primera página del PDF. Si conseguís una receta p4a
# para pymupdf, agregala acá.
requirements = python3,kivy

# Orientación.
orientation = portrait

# --- Android ---------------------------------------------------------------
# Permisos: acceso a almacenamiento. MANAGE_EXTERNAL_STORAGE es el
# "Acceso a todos los archivos" de Android 11+ (la app lo pide en runtime).
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE

# Niveles de API. minapi 24 = Android 7.
android.api = 34
android.minapi = 24

# Arquitecturas. arm64-v8a cubre prácticamente todos los celulares
# modernos (últimos ~8 años). Compilar una sola arch es más rápido.
android.archs = arm64-v8a

# Acepta automáticamente las licencias del SDK al compilar.
android.accept_sdk_license = True

# Pantalla completa desactivada (deja la barra de estado).
fullscreen = 0

[buildozer]

# Nivel de log (2 = detallado, útil para diagnosticar la primera compilación).
log_level = 2
warn_on_root = 1
