"""
Genera el ícono de la app para Meta: un diente blanco simple sobre fondo verde (1024x1024).

Uso (una sola vez, desde la raíz del proyecto):
    pip install pillow
    python scripts/generar_icono.py

Resultado: static/icono-app.png

Truco de calidad: dibujamos a 4 veces el tamaño final y luego reducimos la imagen.
Así los bordes salen suaves (sin "escalones").
"""

from pathlib import Path

from PIL import Image, ImageDraw

TAMANO = 1024
ESCALA = 4  # dibujamos a 4096x4096 y reducimos
VERDE = (15, 143, 111)  # el mismo verde del simulador (#0f8f6f)
BLANCO = (255, 255, 255)
SALIDA = Path(__file__).resolve().parent.parent / "static" / "icono-app.png"


def bezier(p0, p1, p2, p3, pasos=60):
    """Puntos de una curva de Bézier cúbica (la misma clase de curva que usan los SVG)."""
    puntos = []
    for i in range(pasos + 1):
        t = i / pasos
        u = 1 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        puntos.append((x, y))
    return puntos


def contorno_diente():
    """
    Silueta del diente en una cuadrícula de 0 a 100 (luego se escala).
    Corona redondeada arriba, con una leve hendidura central, y dos raíces abajo.
    Cada tramo es una curva (inicio, control 1, control 2, fin) y se encadenan.
    """
    tramos = [
        ((50, 22), (44, 18), (38, 14), (29, 14)),   # hendidura -> borde superior izquierdo
        ((29, 14), (17, 14), (11, 24), (11, 36)),   # esquina superior izquierda
        ((11, 36), (11, 48), (16, 56), (19, 66)),   # lado izquierdo
        ((19, 66), (22, 76), (23, 90), (31, 90)),   # raíz izquierda (punta)
        ((31, 90), (38, 90), (38, 70), (50, 70)),   # entre raíces (sube al centro)
        ((50, 70), (62, 70), (62, 90), (69, 90)),   # raíz derecha (punta)
        ((69, 90), (77, 90), (78, 76), (81, 66)),   # sube por la raíz derecha
        ((81, 66), (84, 56), (89, 48), (89, 36)),   # lado derecho
        ((89, 36), (89, 24), (83, 14), (71, 14)),   # esquina superior derecha
        ((71, 14), (62, 14), (56, 18), (50, 22)),   # borde superior derecho -> hendidura
    ]
    puntos = []
    for tramo in tramos:
        puntos.extend(bezier(*tramo)[:-1])  # sin repetir el punto final de cada tramo
    return puntos


def generar() -> Path:
    grande = TAMANO * ESCALA
    imagen = Image.new("RGB", (grande, grande), VERDE)
    dibujo = ImageDraw.Draw(imagen)

    # El diente ocupa el 62 % del ícono, centrado (deja margen para los recortes redondos de Meta).
    lado = grande * 0.62
    origen_x = (grande - lado) / 2
    origen_y = (grande - lado) / 2 + grande * 0.01  # un poquito más abajo se ve más centrado
    puntos = [(origen_x + x / 100 * lado, origen_y + y / 100 * lado) for x, y in contorno_diente()]
    dibujo.polygon(puntos, fill=BLANCO)

    final = imagen.resize((TAMANO, TAMANO), Image.LANCZOS)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    final.save(SALIDA, "PNG", optimize=True)
    return SALIDA


if __name__ == "__main__":
    ruta = generar()
    print(f"Ícono guardado en {ruta}")
