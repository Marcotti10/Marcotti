# Marcotti Fotos — limpiá tu galería estilo Tinder

App Android que te muestra **todas tus fotos y videos** de a uno (no busca
duplicados) para que decidas con un gesto qué hacer con cada uno:

- 👉 **Derecha → Conservar**
- 👈 **Izquierda → Borrar** (va a una papelera, es reversible)

También hay botones (✕ borrar / ✓ conservar) y un botón **Deshacer**.

## Funciones

- Recorre todo el almacenamiento buscando fotos y videos (saltea `Android/`
  y carpetas ocultas).
- **Previsualización**: la foto se ve completa; en los videos se muestra el
  **primer cuadro** con un ícono de play. Las miniaturas se generan con las
  APIs **nativas de Android** (`BitmapFactory` con corrección de orientación
  EXIF, y `MediaMetadataRetriever` para videos), en segundo plano y con caché.
- Filtro **Todos / Fotos / Videos** y orden **Recientes / Antiguos / Grandes**.
- **Papelera** reversible: restaurar todo o vaciar.
- **Deshacer** la última decisión.
- Tema **claro/oscuro**, interfaz con degradado y tarjetas redondeadas.

## Archivos

| Archivo          | Qué hace                                                  |
|------------------|-----------------------------------------------------------|
| `media.py`       | Escaneo de medios, miniaturas nativas y papelera.         |
| `theme.py`       | Configuración persistente y temas.                        |
| `main.py`        | App Kivy: pantallas, tarjetas, gestos y animaciones.      |
| `buildozer.spec` | Configuración para compilar el `.apk`.                    |

## Compilar

Igual que la app de duplicados (ver README principal), pero parándose en esta
carpeta:

```bash
cd fotos
buildozer android debug
```

El APK también se compila y publica automáticamente con GitHub Actions
(workflow `.github/workflows/build-apk.yml`), en el Release
`Fotos-build-<n>`.
