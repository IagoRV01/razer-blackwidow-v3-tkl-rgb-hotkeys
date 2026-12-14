# Dump del Teclado — Razer BlackWidow V3 Tenkeyless

- **Fecha del dump:** `2026-12-14T16:35:10`
- **Dispositivo:** `Razer BlackWidow V3 Tenkeyless` (`VID: 0x1532`, `PID: 0x0A24`)
- **Versión de firmware:** `v1.2.0.0`
- **Número de serie:** `REDACTED_SERIAL`
- **Distribución / Edición:** `Spanish (Europe) ISO, Quartz` (bytes `0x1080`)
- **Brillo actual leído:** `255 / 255`
- **LEDs individuales detectados:** `88` teclas con coordenadas físicas 3D (caja `{'width': 326.18, 'height': 154.85, 'depth': 42.11}` mm)

## ¿Qué se ha volcado desde el teclado?

1. **`hid_descriptors/*.bin` y `*_decoded.txt`** — Los 9 descriptores HID completos leídos directamente de la flash/USB del teclado en binario puro y desensamblados (interfaces `MI_00`, `MI_01`, `MI_02` Razer Control y `MI_03` HID LampArray).
2. **`device_info.json`** — Telemetría completa del protocolo propietario de Razer (`MI_02`, paquetes de 90 bytes en hexadecimal y decodificados): versión de firmware, número de serie, layout, modo del dispositivo, estado de LEDs y efecto/brillo almacenados en memoria interna.
3. **`lamparray_raw.bin` y `lamparray_geometry.json`** — Volcado binario y estructurado de la tabla interna HID LampArray (`Usage Page 0x59`) almacenada en el firmware del teclado: los **88 LEDs** con sus coordenadas físicas exactas en micrómetros `(X, Y, Z)`, latencia de actualización (`1000 µs`) y código HID de cada tecla española ISO (`Ñ`, `Ç`, `¡`, `º`, `<`, `Intro` ISO, etc.).
4. **`matrix_map.json`** — Mapeo combinado `6×18` del protocolo Razer con las coordenadas físicas reales en milímetros y los códigos de tecla.

## Nota técnica importante sobre el binario ejecutable (Flash MCU)

El **código máquina compilado del microcontrolador** (flash interna del ARM Cortex-M del BlackWidow V3 TKL) **no se puede volcar por USB** por diseño de hardware de Razer:
- El microcontrolador lleva activada la **protección de lectura de memoria flash (RDP / Read-Out Protection)**.
- El protocolo HID de Razer y su bootloader USB son **solo de escritura/actualización** (no existe ningún comando USB para leer páginas de la flash interna).
- Intentar forzar el modo bootloader o enviar comandos no documentados puede dejar el teclado inutilizable (*brick*), por lo que este volcado extrae de forma 100% segura todos los descriptores, tablas de geometría, configuración interna y telemetría que expone el firmware por USB.
