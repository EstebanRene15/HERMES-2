"""
Hermes — hermes/ejecucion/
Agente de ejecución algorítmica. En qué cuenta se usa (demo o real) lo decide
Esteban (rules-changed 2026-10-26); Hermes registra el tipo de cuenta al conectar.

  broker.py     adaptadores: BrokerMT5 (MetaTrader 5) y BrokerSimulado
  guardia.py    límites duros que ninguna señal puede saltarse (kill switch, pérdida diaria...)
  vigilante.py  la "parte humana": lee datos, régimen, spread, eventos y costos reales cada barra
  agente.py     ciclo por barra: barras → señal → guardia → vigilante → orden → journal
  journal.py    registro JSONL por sesión en output/agente/<fecha>/

Modo por defecto: observar (no envía órdenes).
"""
