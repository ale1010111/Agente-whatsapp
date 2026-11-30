"""
Suscribe la app de Meta a la cuenta de WhatsApp Business (WABA).

¿Por qué hace falta?
    Configurar el webhook en el panel le dice a Meta A DÓNDE enviar los avisos.
    Pero los mensajes reales de una cuenta de WhatsApp Business solo se envían a las apps
    "suscritas" a esa cuenta. Si la app no está suscrita, las pruebas del panel llegan
    y los mensajes reales no. Este script revisa eso y, si falta, suscribe la app.

Uso (desde la raíz del proyecto, con el .venv activado):
    python scripts/suscribir_app.py                  # revisa y suscribe si hace falta
    python scripts/suscribir_app.py --solo-consultar # solo muestra el estado, no cambia nada

Usa del .env: WHATSAPP_TOKEN, WHATSAPP_BUSINESS_ACCOUNT_ID y WHATSAPP_API_VERSION.
"""

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WABA_ID = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
VERSION = os.getenv("WHATSAPP_API_VERSION", "v27.0")
BASE = f"https://graph.facebook.com/{VERSION}"


def llamar(metodo: str, ruta: str) -> dict:
    """Llama a la Graph API y devuelve el JSON. Si Meta responde con error, lo muestra y termina."""
    r = httpx.request(metodo, f"{BASE}/{ruta}", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=20)
    datos = r.json()
    if r.status_code >= 400 or "error" in datos:
        error = datos.get("error", {})
        print(f"\n❌ Meta respondió con error ({r.status_code}): {error.get('message', datos)}")
        if error.get("code") == 190:
            print("   El token venció o no es válido. Genera uno nuevo en Meta y ponlo en WHATSAPP_TOKEN.")
        sys.exit(1)
    return datos


def apps_suscritas() -> list[dict]:
    datos = llamar("GET", f"{WABA_ID}/subscribed_apps")
    return [item.get("whatsapp_business_api_data", {}) for item in datos.get("data", [])]


def mostrar(apps: list[dict]) -> None:
    if not apps:
        print("   (ninguna app suscrita)")
    for app in apps:
        print(f"   • {app.get('name', '¿sin nombre?')} (id {app.get('id', '?')})")


def main() -> None:
    solo_consultar = "--solo-consultar" in sys.argv

    if not TOKEN or not WABA_ID:
        print("❌ Faltan datos en el .env: WHATSAPP_TOKEN y/o WHATSAPP_BUSINESS_ACCOUNT_ID.")
        sys.exit(1)

    # 1. ¿Qué app es la dueña del token? (es la que queremos suscribir)
    mi_app = llamar("GET", "app")
    print(f"Tu app (según el token): {mi_app.get('name')} (id {mi_app.get('id')})")

    # 2. ¿Qué apps están suscritas a la cuenta de WhatsApp Business?
    print(f"\nApps suscritas a la cuenta de WhatsApp Business {WABA_ID}:")
    apps = apps_suscritas()
    mostrar(apps)

    if any(str(a.get("id")) == str(mi_app.get("id")) for a in apps):
        print("\n✅ Tu app ya está suscrita. Los mensajes reales deberían llegar al webhook.")
        return

    if solo_consultar:
        print("\n⚠️  Tu app NO está suscrita. Ejecuta el script sin --solo-consultar para suscribirla.")
        return

    # 3. Suscribimos la app (POST sin cuerpo: suscribe la app dueña del token).
    print("\n⚠️  Tu app no está suscrita. Suscribiéndola...")
    resultado = llamar("POST", f"{WABA_ID}/subscribed_apps")
    print(f"   Respuesta de Meta: {resultado}")

    print("\nApps suscritas ahora:")
    apps = apps_suscritas()
    mostrar(apps)
    if any(str(a.get("id")) == str(mi_app.get("id")) for a in apps):
        print("\n✅ Listo. Envía 'hola' desde tu WhatsApp al número de prueba para probar.")
    else:
        print("\n❌ Meta respondió, pero la app todavía no aparece. Revisa los permisos del token.")


if __name__ == "__main__":
    main()
