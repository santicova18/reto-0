# Taller — control de inventario

Aplicación web en español para administrar herramientas, registrar entradas y salidas con historial, proteger el acceso con inicio de sesión y detectar existencias iguales o inferiores al stock mínimo.

## Requisitos

- Python 3.10 o posterior
- Flask (`pip install -r requirements.txt`)

## Ejecutar

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
# Copia el valor generado en SECRET_KEY dentro de .env
python app.py
```

`app.py` carga las variables de `.env` con `python-dotenv`. El archivo `.env` está excluido de Git; no compartas ni publiques su contenido. `DATABASE_PATH` es opcional: si se deja vacío, la base SQLite se crea en `instance/inventario.sqlite`.

Abre http://127.0.0.1:5000. En el primer acceso, crea la cuenta de administrador; después, inicia sesión con esa cuenta.

En producción, configura un `SECRET_KEY` persistente y secreto, ejecuta detrás de un servidor WSGI y usa HTTPS. La aplicación no expone un formulario público de registro después de crear la cuenta inicial.

## Pruebas

```powershell
python -m pytest
```
