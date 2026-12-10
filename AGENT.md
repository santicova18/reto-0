# AGENT.md
## Proyecto
- Flask 3 en español para inventario de taller; SQLite mediante `sqlite3`.
- `app.py` contiene el app factory, esquema, autenticacion, CSRF y todas las rutas.
- `templates/` usa Jinja y `static/style.css` define la interfaz responsive.
- `tests/test_app.py` contiene pruebas de integracion con Flask test client.
## Ejecutar
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```
- Usa Python 3.10+. Configura `SECRET_KEY` persistente y, si hace falta, `DATABASE_PATH`.
- `.env`, `instance/` y SQLite estan ignorados por Git.

## Pruebas y lint
```powershell
python -m pytest
python -m pytest tests/test_app.py::test_movements_update_stock_history_and_low_stock_alert
ruff check app.py tests
```
- Las pruebas usan bases temporales de `tmp_path`; los POST requieren el `csrf_token` de sesion.

## Arquitectura
- `create_app(test_config=None)` crea tablas, habilita foreign keys y abre SQLite en `flask.g`.
- Sesion con usuario en `g.user`; `login_required` protege rutas privadas.
- `/` busca herramientas; `/setup` crea solo la primera cuenta.
- `/tools/new` crea herramientas y movimiento inicial `entrada`.
- `/tools/<id>/movement` actualiza stock e historial; usa `BEGIN IMMEDIATE` y evita stock negativo.
- `/tools/<id>` muestra los ultimos 50 movimientos.
- Stock bajo: `quantity <= min_stock`.

## Convenciones
- Mantener texto, rutas y datos en espanol: `entrada`, `salida`, `Stock bajo`.
- Usar consultas SQLite parametrizadas, validacion con `parse_nonnegative_int()` y errores mediante flash.
- Actualizar `tools.quantity` y `movements` juntos dentro de la transaccion.
- Usar `url_for()` en plantillas y conservar herencia desde `templates/base.html`.

## Lecciones aprendidas
- Para crear la primera cuenta de forma segura ante solicitudes concurrentes, usar `BEGIN IMMEDIATE` y volver a comprobar dentro de la transaccion antes de insertar.
- Validar en el servidor los limites de longitud definidos en los formularios; no confiar solo en el atributo HTML `maxlength`.
- Rechazar enteros mayores que `2**63 - 1` antes de enviarlos a SQLite.
