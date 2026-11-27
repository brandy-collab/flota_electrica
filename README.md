# Flota de tractoras eléctricas con base en Sevilla — app Streamlit

Simulación de tiempos de trayecto con recarga y coste total de propiedad (eléctrico frente a diésel).

## Puesta en marcha

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Pestañas

- **Tiempos de trayecto**: tiempo de ida desde Sevilla a cada destino en tres escenarios de red (hoy, prevista 2027 y propuesta con MCS), comparado con el diésel.
- **Detalle de un trayecto**: cronograma con las fases de conducción, carga, pausas y descansos, y la tabla de paradas.
- **Coste total**: desglose del coste por camión, paso de €/km diésel a €/km eléctrico, puntos de equilibrio y análisis de sensibilidad.
- **Flota y energía**: km, energía y lugar donde se carga.
- **Datos**: rutas, cargadores e infraestructura, editables. Se pueden añadir filas.

Todos los parámetros (batería, consumo, precios, valores residuales, etc.) se ajustan en la barra lateral.

## Ficheros

- `motor.py`: cálculo (sin dependencia de Streamlit; se puede usar desde un notebook).
- `app.py`: interfaz.

## Limitaciones

El modelo es simplificado. No incluye colas en los cargadores, averías, tráfico, desniveles ni tiempos de carga y descarga. Los km y la posición de los cargadores son aproximados. Los costes son hipótesis de trabajo.
