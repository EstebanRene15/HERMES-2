# Patrones detectados

Lecciones extraídas del journal y de las revisiones. Deben ser específicas y
accionables, con la evidencia que las respalda.

Mal: "necesito más disciplina"
Bien: "3 de las últimas 4 pérdidas grandes fueron entradas después de las 11:00
      COL, fuera de la ventana validada"

---


## 2026-10-07 — Lecciones de la construcción y calibración

1. **El costo es la mitad de la historia en 1 minuto.** En un mercado sin edge los
   costos restan 0.07–0.16R por trade (C3). Cualquier hipótesis nueva debe argumentar
   un edge bruto ≥ 0.25R o bajar el costo relativo con stops más amplios o menos
   trades. Si no, no vale la pena testearla.
2. **Contar la multiplicidad es una decisión de diseño, no un detalle.** Contar
   grilla × pliegues (V≈180–370) deja una puerta casi inalcanzable para edges
   realistas (C5). La alternativa debe decidirse ANTES de ver datos reales, nunca
   después de un "casi pasa".
3. **El tamaño de muestra manda más que la estrategia.** Con 5 años de MES, OR
   genera ~700 trades OOS y sweep ~10. Una hipótesis que no puede generar ≥ 400
   trades OOS en el histórico disponible no se puede validar: se descarta por
   diseño o se busca más historia (ES/NQ desde 2010).
4. **Revisar el motor antes de creerle.** Se encontraron 6 errores en v1.0
   (overnight, gaps, p de una cola, régimen, valoración de MNQ, salida por
   max_bars) y faltaba la excursión no realizada para el trailing de Apex. Todos
   inflaban o distorsionaban resultados. Las pruebas en `tests/` deben pasar antes
   de cada corrida.
5. **Nunca valorar MNQ con specs de MES.** Pasar el contrato explícito o dejar que
   se infiera del nombre del archivo.
6. **Proceso:** el pipeline de datos depende de una acción humana (API key y
   aprobación de gasto). Es correcto por regla, pero conviene descargar una sola
   vez la historia más larga posible para no volver a pasar por la puerta de gasto.
