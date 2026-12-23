# Claude en toolanim (MCP)

toolanim trae un servidor MCP: Claude (u otro programa compatible con MCP) maneja la ventana que tienes abierta con los mismos comandos que los scripts ([API.md](API.md)). Puede leer la escena, seleccionar, poner y retocar keys, trabajar con capas, abrir y guardar, y ver el viewport.

## Activarlo

1. En toolanim: *Windows → Claude (MCP) → Allow Claude to Control toolanim*. Viene apagado y queda guardado.
2. Conectar Claude Code, una sola vez:

   ```bash
   claude mcp add --scope user toolanim -- ~/.local/bin/toolanim --mcp
   ```

   En otros clientes: comando `toolanim`, argumento `--mcp`. En Windows, desde el código: `.venv\Scripts\python -m ritmo --mcp`, con la carpeta del repositorio en `PYTHONPATH`. El `toolanim.exe` instalado acepta el mismo `--mcp`, pero en Windows aún no se ha probado.
3. Abrir una sesión nueva de Claude. El orden da igual: toolanim se puede cerrar y volver a abrir.

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `status` | Escena, frame, rango, rigs, selección, cámara, capas y diálogos abiertos. |
| `list_commands`, `command_help` | Los comandos disponibles y su documentación. |
| `query` | Comandos que solo leen (`get_attr`, `keyframes`, `world_position`…). |
| `edit` | Comandos que editan; todos los de una llamada son **un paso de undo**. |
| `file_command` | Abrir, guardar, importar, exportar, playblast. Pide confirmación para sobrescribir un archivo o descartar cambios. |
| `list_menus`, `ui_command` | Menús y botones, para lo que no tiene comando. |
| `screenshot` | Imagen del viewport o de la ventana, en el frame que se pida. |
| `run_python` | Python libre. Apagado: se permite en *Windows → Claude (MCP) → Allow Python Code*. |
| `use_window` | Elige la ventana cuando hay varias abiertas. |

## Seguridad

- La conexión es un socket local de tu usuario (en Windows, un *named pipe*); no abre ningún puerto de red.
- Mientras arrastras con el ratón, los comandos esperan. Con un diálogo abierto se rechazan y Claude lo avisa.
- *Allow Python Code* da a Claude el mismo acceso a tus archivos que tiene toolanim. `ui_command` llega a cualquier menú de la ventana.

## Para contribuir

- `ritmo/mcp/access.py` clasifica los comandos: lectura, archivos o interfaz. Uno nuevo cuenta como edición mientras no se añada a una lista, así que **los que tocan archivos hay que añadirlos a `FILES`**.
- `ritmo/mcp/bridge.py` es el lado de la ventana y `ritmo/mcp/server.py` el servidor (solo librería estándar).
- `python tests/ui_mcp_test.py samples/hero.rrig.json` lo prueba entero.
