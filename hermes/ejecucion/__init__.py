"""
Hermes — hermes/ejecucion/
Agente de ejecución SOLO en cuenta demo (rules-changed 2026-10-26).

  broker.py     adaptadores: BrokerMT5 (MetaTrader 5, verifica cuenta demo) y BrokerSimulado
  guardia.py    límites duros que ninguna señal puede saltarse (demo, kill switch, pérdida diaria...)
  vigilante.py  la "parte humana": lee datos, régimen, spread, eventos y costos reales cada barra
  agente.py     ciclo por barra: barras → señal → guardia → vigilante → orden → journal
  journal.py    registro JSONL por sesión en output/demo/<fecha>/

Nunca opera dinero real. Modo por defecto: observar (no envía órdenes).
"""
