# Agente de WhatsApp para clínicas dentales

Contexto para Claude en futuras sesiones. Léelo antes de trabajar.

## Producto
Agente de WhatsApp con IA que responde preguntas de pacientes de una clínica dental,
consulta horarios libres, agenda, reprograma y cancela citas, envía recordatorios un día
antes y deriva a recepción ante urgencias o cuando el paciente pide una persona.

- Demo: clínica ficticia "Sonrisa Demo" en Trinidad, Beni, Bolivia (datos inventados,
  precios en Bs).
- Futuro: multiclínica (cada número de WhatsApp apunta a la configuración de su clínica).

## Stack (no cambiar sin consultar al usuario)
- Python 3.12 + FastAPI + Uvicorn. Entorno virtual en `.venv`.
- WhatsApp Cloud API oficial de Meta (nada de librerías no oficiales por QR).
- IA intercambiable detrás de una interfaz: Gemini (capa gratuita) para la demo,
  Claude Haiku 5.5 en producción. Se elige con una variable de entorno.
- Agente propio sin frameworks pesados: ciclo modelo -> herramienta -> modelo, máx. 5 vueltas.
- Agenda vía "adaptador de agenda" (interfaz); primera implementación: Google Calendar.
- SQLAlchemy con SQLite en la demo (PostgreSQL en producción).
- APScheduler para recordatorios. pytest para pruebas.
- Configuración y claves en `.env` (nunca se sube a git); `.env.example` como plantilla.

## Estructura prevista
```
app/main.py, app/config.py
app/canales/      whatsapp.py, simulador.py
app/agente/       ciclo.py, prompts.py, herramientas.py, reglas.py
app/ia/           proveedor.py
app/agenda/       interfaz + google_calendar.py
app/datos/        modelos.py
app/tareas/       recordatorios.py
clinicas/         sonrisa-demo.yaml
tests/
```

## Herramientas del agente
ver_disponibilidad, agendar_cita, buscar_citas_del_paciente, reprogramar_o_cancelar,
derivar_a_recepcion.

## Reglas fijas (en el código, no solo en el prompt)
- Palabras de urgencia (sangrado, dolor fuerte, hinchazón, accidente) derivan a recepción
  antes de llamar al modelo.
- Precios solo desde la configuración de la clínica; si no están, deriva.
- Nunca diagnostica ni recomienda medicamentos.
- Confirma servicio, fecha y hora antes de agendar.
- Si la conversación está en manos de recepción, el agente no responde.

## Plan por pasos
1. Servidor mínimo con FastAPI (rutas `/` y `/salud`). ✅
2. Agente con IA en un simulador web (chat en el navegador) con datos de la clínica. ✅
   (modelo Gemini: `gemini-3.5-flash-lite`; historial en memoria en app/agente/historial.py)
3. Herramientas conectadas a Google Calendar. ✅
   (app/agenda: interfaz + memoria + google_calendar; disponibilidad.py calcula turnos libres;
   AGENDA_TIPO=memoria|google; ciclo de máx. 5 vueltas en app/agente/ciclo.py)
4. Reglas de urgencia, derivación y límite de vueltas. ✅
   (app/agente/reglas.py: urgencias y pedido de persona sin IA, confirmación antes de agendar
   comprobada en código; conversación derivada = agente calla tras un aviso; panel en /recepcion)
5. Conexión a WhatsApp Cloud API (número de prueba + túnel de Cloudflare + webhook). ✅ código
   (app/canales/whatsapp.py: /webhook/whatsapp con firma, repetidos y segundo plano;
   multiclínica por whatsapp_phone_number_id en el YAML; app/agente/fabrica.py = un agente
   por clínica compartido con simulador y /recepcion; /privacidad; iniciar_tunel.bat)
6. Recordatorios automáticos.
7. Pruebas, README y preparación para el portafolio.

## Forma de trabajar
- El usuario usa Windows con PowerShell y quiere aprender: explicar en español.
- Un paso a la vez. Antes de cada paso, explicar en pocas líneas qué y por qué;
  al terminar, decir cómo probarlo.
- Esperar confirmación del usuario antes de pasar al siguiente paso.
- Al terminar cada paso: commit con mensaje claro en español y push a GitHub.
- Nunca subir claves ni `.env`. Si hace falta una clave, decir dónde conseguirla y que
  el usuario la ponga en `.env`.
- Código simple y comentado en español.

## Comandos útiles
Atajo: doble clic en `iniciar.bat` (raíz del proyecto) activa el `.venv`, arranca el servidor
y abre el simulador en el navegador. `iniciar_tunel.bat` abre el túnel de Cloudflare al puerto 8000
(la URL trycloudflare cambia cada vez: hay que actualizarla en el webhook de Meta).

```powershell
.\.venv\Scripts\Activate.ps1          # activar el entorno virtual
pip install -r requirements.txt       # instalar dependencias
uvicorn app.main:app --reload         # arrancar el servidor en http://127.0.0.1:8000
```
