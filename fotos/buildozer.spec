[app]

title = Marcotti Fotos
package.name = marcottifotos
package.domain = com.marcotti

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,ttf

version = 1.0

# Sólo Kivy/pyjnius (las miniaturas usan APIs nativas de Android vía pyjnius,
# que python-for-android incluye automáticamente).
requirements = python3,kivy

orientation = portrait

# Permisos de almacenamiento y de medios (Android 13+ usa READ_MEDIA_*).
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE,READ_MEDIA_IMAGES,READ_MEDIA_VIDEO

android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True

fullscreen = 0

[buildozer]
log_level = 2
warn_on_root = 1
