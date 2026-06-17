# Marcotti

Este repo contiene **dos apps** Android (Kivy):

1. **Marcotti Duplicados** (en la raíz) — busca archivos duplicados y los
   revisás estilo Tinder. Ver abajo.
2. **Marcotti Fotos** (carpeta [`fotos/`](fotos/)) — te muestra **todas tus
   fotos y videos** de a uno para decidir cuáles borrar (no busca duplicados).
   👉 derecha = conservar, 👈 izquierda = borrar. Ver [`fotos/README.md`](fotos/README.md).

Ambas se compilan solas con GitHub Actions y publican su `.apk` en Releases
(`Duplicados-build-<n>` y `Fotos-build-<n>`).

---

# Marcotti — Buscador de Duplicados (estilo Tinder)

App para Android que busca **archivos duplicados** en tus carpetas de
**Descargas** y **Documentos** y te deja decidir cuáles borrar con una
interfaz de *swipe* tipo Tinder.

- 👈 **Swipe a la izquierda → Conservar** (no borrar)
- 👉 **Swipe a la derecha → Borrar** (se mueve a una papelera, es reversible)

También hay botones **Conservar / Borrar** por si no querés usar gestos.

## Funciones (v2.0)

- **Filtro por tipo de archivo** (Imágenes, PDF, Documentos, Videos, Audio,
  Comprimidos, Otros).
- **Previsualización** del archivo en la tarjeta: imágenes directas y la
  **primera página de los PDF** renderizada con el motor **nativo de Android**
  (`PdfRenderer` vía pyjnius), en un hilo y con caché para que vaya fluido.
- **Borrado inteligente**: borra de una sola vez todo lo que está 100%
  repetido (con confirmación opcional).
- **Papelera**: ver, **restaurar** (vuelve a su carpeta original) o **vaciar**.
- **Configuración**: tema **claro/oscuro**, activar/desactivar preview,
  calidad de preview (baja/media/alta) y confirmación del borrado inteligente.
- **Animaciones** suaves al revisar (entrada con efecto y rotación al deslizar).

## ¿Cómo detecta los duplicados?

Compara en cascada (de lo más rápido a lo más costoso), tal como se pidió:

1. **Nombre** del archivo.
2. **Peso** (tamaño en bytes).
3. **Primera página / primer bloque** del contenido.
4. **Hash completo (SHA-256)** para confirmar que son **idénticos byte a byte**.

Sólo marca como duplicados los archivos **realmente idénticos** (mismo tamaño
y mismo hash). Dos archivos con el **mismo nombre pero distinto contenido NO
se borran**. Y detecta también duplicados con **nombres distintos** pero mismo
contenido (ej.: `factura.pdf` y `copia_factura.pdf`).

> El borrado es **reversible**: los archivos van a una papelera dentro de
> Descargas (`.MarcottiDuplicados_Papelera`). Al final podés vaciarla en forma
> definitiva.

## Archivos del proyecto

| Archivo           | Qué hace                                                        |
|-------------------|----------------------------------------------------------------|
| `dedup.py`        | Lógica de detección + categorías + papelera (sin UI).          |
| `appconfig.py`    | Configuración persistente (JSON) y temas claro/oscuro.         |
| `preview.py`      | Render de la 1ª página de PDF (nativo Android / PyMuPDF en PC).|
| `main.py`         | App Kivy: pantallas, swipe, animaciones, papelera, settings.   |
| `buildozer.spec`  | Configuración para compilar el `.apk`.                         |
| `requirements.txt`| Dependencias.                                                   |

## Probar la lógica en la PC (rápido)

```bash
python3 dedup.py /ruta/a/una/carpeta
```

Lista los grupos de duplicados y cuánto espacio se liberaría, sin borrar nada.

## Probar la app en la PC (con ventana)

```bash
pip install kivy
python main.py
```

En la PC escanea tu carpeta de usuario (`$HOME`); en Android usa Descargas y
Documentos.

## Compilar el APK para Android

La compilación de un APK con buildozer se hace en **Linux** (o WSL en Windows).

```bash
# 1. Instalar dependencias del sistema (Ubuntu/Debian)
sudo apt update
sudo apt install -y git zip unzip openjdk-17-jdk python3-pip \
    autoconf libtool pkg-config zlib1g-dev libncurses5-dev \
    libncursesw5-dev libtinfo5 cmake libffi-dev libssl-dev

# 2. Instalar buildozer
pip install --user buildozer cython

# 3. Compilar (la PRIMERA vez descarga el SDK/NDK y tarda bastante)
buildozer -v android debug
```

El APK queda en `bin/marcottiduplicados-1.0-arm64-v8a_armeabi-v7a-debug.apk`.

### Instalarlo en el celular

- **Por USB** (con depuración USB activada):
  ```bash
  buildozer android deploy run
  ```
- **A mano**: copiá el `.apk` al celular y abrilo (hay que permitir
  "instalar apps de orígenes desconocidos").

### Permisos en el celular

La primera vez, la app abre la pantalla de **"Acceso a todos los archivos"**
(Android 11+). Activá el permiso para Marcotti Duplicados y volvé a la app.
Sin ese permiso no puede leer ni borrar archivos.

## Nota sobre el preview de PDFs

En **Android** la primera página del PDF se renderiza con el motor **nativo
del sistema** (`android.graphics.pdf.PdfRenderer`, vía pyjnius): no necesita
dependencias extra y es rápido. En **PC**, si querés ver el preview de PDF al
probar con `python main.py`, instalá PyMuPDF (`pip install pymupdf`); si no
está, se muestra un ícono "PDF" (la detección de duplicados funciona igual).
