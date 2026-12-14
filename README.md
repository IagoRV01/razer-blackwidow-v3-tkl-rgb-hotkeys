# Razer BlackWidow V3 TKL — Dump + Control RGB por Atajos

Proyecto creado para el **Razer BlackWidow V3 Tenkeyless (Spanish ISO Quartz, `VID 1532:0A24`, firmware `v1.2.0.0`)**.

## Requisitos

- Windows 10 / 11
- Python 3.10+
- Instalar dependencias:
  ```bash
  pip install -r requirements.txt
  ```

---

## 1. Volcado del Teclado (`keyboard_dump/`)

El script `dump_keyboard.py` extrae de forma segura por USB todo lo que expone el firmware del teclado:
- `keyboard_dump/firmware_dump_report.md` — Informe técnico completo (incluye el motivo por el que el binario ejecutable de la flash interna ARM no puede volcarse por USB debido a la protección hardware RDP de Razer).
- `keyboard_dump/hid_descriptors/` — Los **9 descriptores HID** completos en binario puro (`.bin`) y desensamblados (`_decoded.txt`).
- `keyboard_dump/device_info.json` — Telemetría del protocolo propietario de Razer (`MI_02`, paquetes de 90 bytes en hex y decodificados).
- `keyboard_dump/lamparray_raw.bin` y `keyboard_dump/lamparray_geometry.json` — Tabla interna HID LampArray (`Usage Page 0x59`) con los **88 LEDs**, sus coordenadas físicas reales en micrómetros `(X, Y, Z)` y códigos HID de todas las teclas españolas ISO (`Ñ`, `Ç`, `<`, `¡`, `º`, `Intro` ISO...).
- `keyboard_dump/matrix_map.json` — Mapeo combinado `6×18` Razer ↔ geometría física real.

---

## 2. Control RGB en Segundo Plano (100% por Atajos)

No abre ninguna ventana: corre silenciosamente en segundo plano (con un pequeño icono discreto en la bandeja del sistema) y se controla directamente con el teclado, sin necesitar Razer Synapse ni OpenRGB.

> **Nota para teclado español:** Los atajos usan **Ctrl + Alt Izquierdo**. `AltGr` (Alt Derecho) queda explícitamente excluido para que puedas escribir `@`, `#`, `€`, `[`, `]`, `{`, `}`, `\` con total normalidad.

### Atajos Globales

| Atajo | Acción |
| :--- | :--- |
| **`Ctrl + Alt + →`** | Siguiente animación |
| **`Ctrl + Alt + ←`** | Animación anterior |
| **`Ctrl + Alt + ↑` / `↓`** | Subir / Bajar brillo (muestra barra en teclas `1..0`) |
| **`Ctrl + Alt + RePág` / `AvPág`** | Subir / Bajar velocidad (muestra barra en `F1..F10`) |
| **`Ctrl + Alt + C`** | Cambiar paleta de colores (9 paletas) |
| **`Ctrl + Alt + R`** | Salto rápido a **Reactivo Puro** (luces apagadas, solo tecla pulsada) |
| **`Ctrl + Alt + W`** | Salto rápido a **Ola Arcoíris** |
| **`Ctrl + Alt + 1` .. `9`** | Salto directo a animaciones 1–9 |
| **`Ctrl + Alt + 0`** | **Apagar / Encender** todas las luces |
| **`Ctrl + Alt + F12`** | Cerrar el programa limpiamente |

### 12 Animaciones Incluidas

1. **Ola Arcoíris (`wave`)** — Ola diagonal fluida sobre las coordenadas reales en milímetros.
2. **Reactivo Puro (`reactive`)** — Todas las luces apagadas; solo se ilumina la tecla exacta que pulsas con estela suave.
3. **Onda Expansiva Reactiva (`ripple`)** — Teclado oscuro; cada pulsación dispara una onda circular real en milímetros.
4. **Láser en Cruz Reactivo (`crosshair`)** — Teclado oscuro; dispara haces láser por toda la fila y columna de la tecla pulsada.
5. **Lluvia Matrix (`matrix`)** — Cascada digital vertical con cabezas brillantes y gotas extra donde tecleas.
6. **Fuego Vivo (`fire`)** — Llamas orgánicas subiendo desde la barra espaciadora; teclear aviva las chispas.
7. **Aurora Boreal (`aurora`)** — Cortinas suaves de esmeralda, cian y violeta flotando en 2D.
8. **Vórtice Cósmico (`vortex`)** — Espiral galáctica girando desde el centro del teclado.
9. **Lluvia de Meteoros (`meteors`)** — Cielo nocturno con estrellas titilantes y meteoros diagonales.
10. **Velocímetro WPM (`wpm_heat`)** — Mide tu velocidad escribiendo en vivo (azul tranquilo → cian → verde → oro → magma).
11. **Radar / Sonar (`radar`)** — Haz de sonar giratorio que ilumina objetivos dejados por tus teclas pulsadas.
12. **Respiración Galáctica (`breathing`)** — Respiración orgánica multicolor suave.

---

## 3. Cómo Iniciarlo

- **Modo silencioso (recomendado):** Doble clic en `Iniciar_Teclado_RGB.vbs`.
- **Inicio automático con Windows:** Doble clic en `Instalar_Inicio_Automatico.bat` (o desde el menú clic derecho del icono de la bandeja).
- **Modo consola (ver logs):** Doble clic en `Iniciar_Teclado_RGB_Consola.bat`.
