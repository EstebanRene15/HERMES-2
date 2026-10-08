# Hermes — sistema de investigación cuantitativa

Motor de backtesting, clasificación de régimen y simulación de reglas de prop
firms para scalping en micro futuros CME.

```
hermes/
├── run_research.py          # pipeline completo de Fase 1
├── verificacion-reglas.md   # protocolo de verificación + matriz de decisión
├── config/propfirms.json    # reglas fechadas, con nivel de confianza por campo
└── core/
    ├── data.py              # carga, indicadores de sesión, generador sintético
    ├── engine.py            # backtester, modelo de costos, métricas
    ├── regime.py            # clasificador de régimen (reglas y GMM)
    ├── strategies.py        # las tres familias de Fase 1
    ├── walkforward.py       # walk-forward con corrección por búsqueda múltiple
    └── prop_sim.py          # simulador de reglas prop
```

## Instalación

```bash
pip install numpy pandas scipy scikit-learn
```

## Uso

```bash
# Verificar que el motor corre (datos sintéticos, NO valida estrategias)
python run_research.py --sintetico --dias 400 --demo-prop

# Investigación real
python run_research.py --csv datos/mes_1m.csv --contratos 4

# Con clasificador GMM de régimen
python run_research.py --csv datos/mes_1m.csv --gmm --contratos 4
```

Opciones: `--contrato MES|MNQ|MGC`, `--slippage` (ticks por lado),
`--dias-is` / `--dias-oos` (ventanas de walk-forward), `--seed`.

## Obtener datos reales

El contenedor donde se construyó esto no tiene salida a proveedores de datos de
mercado, así que este paso corre en tu máquina. Opciones, de mejor a peor para
este uso:

1. **Databento** — datos CME de calidad institucional, incluidos ticks. De pago,
   pero suele haber créditos de prueba. Es la opción correcta si el proyecto va
   en serio.
2. **NinjaTrader** — licencia gratuita con simulador y descarga de datos
   históricos intradía. Suficiente para empezar sin gastar.
3. **Tradovate** — exportar desde una cuenta demo.
4. **Interactive Brokers** — API con histórico de 1 minuto, requiere cuenta.

El CSV necesita columnas `datetime, open, high, low, close, volume`. `cargar_csv`
detecta variantes comunes del nombre de la columna de tiempo y convierte a
America/New_York.

**Cuánto histórico:** las estrategias de baja frecuencia como opening_range dan
alrededor de una operación cada dos o tres días. Para llegar a 200 operaciones
out-of-sample necesitas varios años de datos, no varios meses. Presupuestar de
entrada 3 a 5 años de 1 minuto.

## Cómo leer los resultados

**Solo cuenta el out-of-sample.** La expectancy in-sample está contaminada por
la selección de parámetros; aparece en el log únicamente para poder medir la
degradación.

**El p-valor corregido es el que manda.** Si se probaron 36 variantes, un
p=0.0006 sin corregir se convierte en 0.0199 corregido. Con grillas más grandes
la corrección castiga más, y por eso las grillas en `strategies.py` son
deliberadamente pequeñas.

**Degradación IS→OOS.** Algo de degradación es normal y sana. Degradación
negativa grande (el OOS peor que cero cuando el IS era positivo) significa que
el grid search estuvo ajustando ruido.

**Puerta de Fase 1:** n_oos ≥ 200, expectancy > 0, p corregido < 0.05. El script
la evalúa solo y dice PASA o NO PASA. Que ninguna estrategia pase es un
resultado válido, no un fallo del sistema.

## Supuestos del backtester

Están documentados en `engine.py` y conviene tenerlos presentes al interpretar:

- Señal al cierre de la barra i, entrada en la apertura de i+1. Sin esto hay
  lookahead.
- Si una barra toca stop y objetivo, se asume stop. Sin datos de tick no hay
  forma de saber el orden real; el supuesto conservador es el correcto.
- Una posición a la vez.
- Costos siempre incluidos: comisión round-turn más slippage configurable a la
  entrada y a la salida.

El slippage por defecto es medio tick por lado. Para MES en horario líquido es
razonable; en apertura o en noticias es optimista. Correr con `--slippage 1.0`
como escenario de estrés — si la estrategia solo funciona con slippage bajo,
no funciona.

## Advertencia sobre datos sintéticos

El generador de `data.py` produce estructura de sesión realista, pero no tiene
microestructura real. Cualquier edge que aparezca corriendo `--sintetico` es
artefacto del generador: el generador crea días de tendencia con drift, y una
estrategia de ruptura naturalmente captura ese drift. Sirve para verificar que
el motor calcula bien. Nada más.
