# Voice Launcher

Abre aplicaciones de Windows con tu voz. Presionás **Ctrl + \`** , hablás, y se abre el programa.

## Requisitos

- Windows 10/11
- Python 3.12 o superior
- Un micrófono funcionando

## Instalación

```powershell
# 1. Clonar o descargar el proyecto
cd VoiceApp

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. (Opcional pero recomendado) Descargar modelo offline
.\download_model.ps1
```

Con el modelo Vosk instalado funciona **sin internet**. Sin él, usa Google Speech-to-Text (necesita conexión).

## Uso

```powershell
python app.py
```

La app se minimiza a la bandeja de sistema. Presioná **Ctrl + \`** (backtick, la tecla al lado del 1):

| Acción | Resultado |
|---|---|
| Presionás Ctrl+\` | Escuchás un **beep agudo** → hablá |
| Dejás de hablar 1.2s | Escuchás un **beep grave** → procesa |
| Beep grave + muestra app | Abre el programa |
| Beep grave + "No entendí" | Te muestra un diálogo para enseñarle la app |
| Presionás Ctrl+\` de nuevo | Cancela la grabación |

### Cambiar micrófono

Abrí la ventana (`Mostrar` desde la bandeja) y usá **"Cambiar Micrófono"**.

### Inicio automático

```powershell
# Agregar al inicio de Windows
.\install_startup.bat
```

O desde la app:

```powershell
python app.py --startup
python app.py --nostartup   # para sacarlo
```

## Cómo funciona

```
Hotkey Ctrl+` → AudioCapturer (VAD) → Recognizer → Matcher → ShellExecuteW
                                    ↕                ↕
                              Vosk (offline)    Entrenamiento local
                              Google STT        Palabras especiales
                              (fallback)        Fuzzy matching
```

- **AudioCapturer**: Graba con detección automática de silencio (VAD por energía). Perfila el ruido ambiente al empezar.
- **Recognizer**: Intenta Vosk primero (offline). Si no reconoce o no está disponible, usa Google STT.
- **Matcher**: Busca la app por nombre exacto, palabras clave ("abrir Chrome"), mapeo especial ("bloc de notas" → notepad), o fuzzy matching con rapidfuzz. También permite enseñarle comandos personalizados.

## Archivos del proyecto

```
VoiceApp/
├── app.py              # Punto de entrada, UI, hotkey
├── audio_capture.py    # Grabación con VAD y beeps
├── recognizer.py       # Vosk + Google Speech-to-Text
├── matcher.py          # Búsqueda y matching de apps
├── scanner.py          # Escaneo de ejecutables
├── requirements.txt    # Dependencias Python
├── download_model.ps1  # Descarga modelo Vosk español
├── install_startup.bat # Instalación en inicio de Windows
├── config.json         # Config del micrófono (no se sube)
├── training_data.json  # Comandos entrenados (no se sube)
└── models/             # Modelo Vosk (no se sube)
```

## Solución de problemas

| Problema | Causa posible | Solución |
|---|---|---|
| `No se detectó voz` | Micrófono incorrecto o ruido muy bajo | Cambiar micrófono desde la ventana |
| `Error de conexión` | Sin internet y sin modelo Vosk | Descargar modelo con `.\download_model.ps1` |
| No aparece en la bandeja | `pystray` no instalado | `pip install pystray` |
| No abre la app que quiero | Enseñale con el diálogo que aparece | O editar `training_data.json` |

## Build con PyInstaller

```powershell
pip install pyinstaller
pyinstaller VoiceLauncher.spec
```

El `.exe` se genera en `dist/VoiceLauncher.exe`.
