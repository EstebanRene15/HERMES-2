# Ejecución con MT5 — guía de puesta en marcha

Desde v1.4 Hermes ejecuta órdenes vía MetaTrader 5. En qué cuenta se usa (demo o real) y
cuándo lo decide Esteban (rules-changed 2026-10-26, segunda entrada). Hermes imprime y
registra `CUENTA DEMO` o `CUENTA REAL` al conectar; no bloquea ninguna de las dos.

## Qué hace `hermes ejecutar`

Un ciclo por barra de 1 minuto:

| Paso | Módulo | Qué pasa |
|---|---|---|
| 1 | `broker.py` | informa tipo de cuenta (DEMO/REAL), trae las últimas N barras cerradas, tick, posiciones, trades del día |
| 2 | `core/data.py`, `core/regime.py` | RTH, indicadores (VWAP, ATR, OR...), régimen por reglas |
| 3 | `core/strategies.py`, `core/signal.py` | la estrategia sobre la última barra cerrada → tarjeta con stop, objetivo, tamaño |
| 4 | `guardia.py` | límites duros: kill switch, pérdida diaria, cierre forzado, ventana, tope de operaciones, una posición a la vez, spread, contratos, modo |
| 5 | `vigilante.py` | lee datos, mercado, spread, eventos CPI/NFP, slippage real, cuenta, posición, señal, puerta → `continuar / pausar / detener` + pensamiento escrito |
| 6 | `broker.py` | orden a mercado con SL/TP solo si hay señal, la guardia permite y el vigilante dice continuar |
| 7 | `journal.py` | todo a `output/agente/<fecha>/` (`eventos.jsonl`, `vigilia.jsonl`, `trades.jsonl`) |

Misma lógica que el motor: decisión al cierre de la barra i, fill en la i+1, una posición,
salida por stop, objetivo o `max_bars`, nunca overnight (cierre forzado 15:55 ET).

## Modos

| Modo | Envía órdenes | Cuándo usarlo |
|---|---|---|
| `observar` (default) | nunca | primeras conexiones: verificar datos, zona horaria, símbolo, pensamientos del vigilante |
| `tuberia` | sí, tamaño fijo `max_contratos` (1) | medir fills, slippage real y latencia. **No es evidencia de edge** y el journal lo marca así |
| `senal` | solo si la celda tiene veredicto **PASA** archivado en `validaciones.json` | hoy ninguna celda lo tiene: equivale a `observar` |

## Puesta en marcha (una vez)

1. **Broker con micro futuros CME en MT5.** Hermes está construido sobre MES/MNQ reales (datos
   Databento, costos CME). Brokers de CFD (NAS100/US500) son otro instrumento: otros costos,
   horarios y microestructura; nada de la Fase 1 aplica tal cual. Buscar un broker de futuros que
   ofrezca MT5 (p. ej. AMP Futures). Verificar el nombre del símbolo en Market Watch.
2. **Instalar el terminal MT5 del broker** y entrar con la cuenta que Esteban decida (demo o real).
3. **Paquete Python** (solo Windows):
   ```powershell
   .\.venv\Scripts\pip install -e ".[mt5]"
   ```
4. **Credenciales** (opcional: si el terminal ya está conectado, `mt5.initialize()` usa esa cuenta):
   ```powershell
   [Environment]::SetEnvironmentVariable('HERMES_MT5_LOGIN',    '12345678', 'User')
   [Environment]::SetEnvironmentVariable('HERMES_MT5_PASSWORD', '...',      'User')
   [Environment]::SetEnvironmentVariable('HERMES_MT5_SERVER',   'Broker-Server', 'User')
   ```
   Nunca en archivos del repo (regla dura 6).
5. **Config** `config/hermes.toml`, sección `[agente]`:
   - `[agente.simbolos]`: nombre exacto del contrato en el broker (`MES = "MESZ5"`, por ejemplo).
   - `tz_broker`: zona horaria del servidor MT5 (en el terminal: Ayuda → Acerca de, o la hora del
     Market Watch vs. UTC). Si está mal, el vigilante lo detecta como "atraso" y la guardia no opera.
   - `[agente.limites]`: 1 contrato, 3 operaciones/día, −150 USD/día, spread ≤ 2 ticks, ventana
     09:30–15:30 ET, cierre forzado 15:55 ET. Cambiarlos = entrada en `state/rules-changed.md`.

## Primera sesión

```powershell
# 1. sin órdenes: 5 ciclos para ver que la barra está "al día" y el símbolo responde
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo observar --ciclos 5

# 2. una sesión completa observando (Ctrl+C para parar; cierra lo de Hermes si hubiera algo)
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo observar

# 3. tubería: 1 contrato durante una sesión
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo tuberia --ciclos 390
```

Revisar después `output/agente/<fecha>/`:
- `vigilia.jsonl`: un pensamiento por barra. Si aparece `alerta datos`, revisar `tz_broker` o el feed.
- `trades.jsonl`: cada fill con `slippage_pts` (entrada real vs. cierre de la señal). El modelo
  del backtest asume 0.5 tick base / 1.0 estrés. Si la cuenta da más, Fase 2 lo tiene que absorber.
- `eventos.jsonl`: señales, bloqueos de la guardia con motivo, órdenes, cierres.

## Kill switch

Crear el archivo `state/KILL_SWITCH` (cualquier contenido). En el siguiente ciclo la guardia cierra
todas las posiciones de Hermes y no abre más hasta que el archivo desaparezca.

```powershell
New-Item state\KILL_SWITCH -ItemType File
```

## Ensayo sin terminal (broker simulado)

```powershell
# datos reales descargados (últimas 3 sesiones de datos/mes_1m.parquet), sin órdenes
.\.venv\Scripts\hermes ejecutar --broker simulado --dias 3 --modo observar
# sintético, tubería (solo para ver la mecánica)
.\.venv\Scripts\hermes ejecutar --broker simulado --sintetico --dias 1 --modo tuberia
```

El simulado reproduce las barras una a una con los mismos supuestos conservadores del motor
(fill en la apertura siguiente ± 0.5 tick; si una barra toca stop y objetivo, stop).

## Puerta de tubería (propuesta, antes de Fase 2)

Para considerar la tubería "calibrada" y usarla como Fase 2 cuando exista una celda que pase
Fase 1: ≥ 5 sesiones en vivo sin `alerta datos`; ≥ 20 fills en `tuberia` con slippage
real medio ≤ 1.0 tick; 0 posiciones overnight; kill switch probado en vivo al menos una vez.
Nada de esto dice si hay edge. Eso solo lo dice la puerta de Fase 1. Con qué cuenta se hace es decisión de Esteban.

## Lo que sigue (no construido)

- Narrativa del vigilante con Claude API (pensamiento en lenguaje natural sobre el contexto).
  Gasta créditos: requiere confirmación de Esteban (regla 2). La versión actual es determinista y gratis.
- Varias estrategias/contratos en paralelo en un mismo proceso.
- Reconciliación con los deals de MT5 cuando el ticket de posición y el de orden difieren (depende del broker).
