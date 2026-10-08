# Reglas de riesgo — Hermes

Estas reglas existen porque la causa de muerte más común de una cuenta fondeada
no es una mala estrategia: es una buena estrategia operada con mal tamaño
después de una pérdida.

## 1. Puerta de capital

No se paga ningún fee de evaluación hasta cumplir TODO lo siguiente:

- Backtest walk-forward out-of-sample con expectancy positiva neta de comisiones
  y slippage modelado
- Mínimo ~200 operaciones out-of-sample
- Significancia estadística evaluada explícitamente (no basta con que la curva
  se vea bonita)
- Simulación con `prop_sim.py` mostrando supervivencia razonable bajo las reglas
  de la firma objetivo
- Forward test en simulado que replique el backtest dentro de un margen definido
  de antemano

Si falta cualquiera, la respuesta es "todavía no". No "casi" ni "démosle con
poquito".

## 2. Sizing

- El tamaño de posición sale del barrido de sizing, no del ánimo ni del saldo.
- El óptimo NO es el que maximiza el P&L esperado. Es el que maximiza la
  probabilidad de llegar a retirar. Suelen ser puntos muy distintos.
- Un aumento de tamaño requiere: (a) nueva corrida del simulador, (b) al menos
  20 sesiones de desempeño estable en el tamaño actual.
- Después de una pérdida, el tamaño no sube. Nunca. Es el mecanismo por el que
  una racha normal se convierte en cuenta muerta.

## 3. Límites de sesión

- **Kill switch diario:** al alcanzar el límite, la sesión termina. Sin
  excepciones, sin "una más".
- **Kill switch por operaciones:** tres pérdidas consecutivas cierran el día,
  aunque no se haya tocado el límite en dinero. Tres seguidas suele significar
  que el régimen cambió o que la ejecución se degradó.
- **Ventana horaria:** solo se opera dentro de la ventana validada. Operar fuera
  de ella es operar una estrategia distinta a la testeada.

## 4. Protocolo de drawdown

Medido sobre el pico de la cuenta:

| Drawdown | Acción |
|---|---|
| 25% del máximo permitido | Alerta. Revisar si la ejecución se desvió del plan |
| 40% | Reducir tamaño a la mitad hasta recuperar la mitad de lo perdido |
| 60% | Parar de operar. Revisión completa antes de volver |

La reducción de tamaño en drawdown es asimétrica a propósito: se baja rápido y
se sube lento. Esa asimetría es lo que hace sobrevivible una racha mala.

## 5. Reglas de la firma

- Verificar los términos vigentes contra la fuente antes de cualquier decisión
  con dinero. Las firmas cambian reglas y precios con frecuencia.
- Modelar la regla de consistencia ANTES de operar, no cuando el retiro se
  bloquee. Un día excepcionalmente bueno puede inhabilitar el retiro completo.
- Llevar registro independiente de todas las operaciones. Si la firma cierra o
  cambia reglas, ese registro es lo único que queda.
- No usar EAs ni copy trading sin verificar que la firma lo permita. Es causa
  común de anulación de cuenta y de retiros negados.

## 6. Presupuesto

Presupuesto total comprometido: menos de US$200.

- Fases 0 y 1: gasto cero
- Reserva mínima: ~US$100 para un reset o segundo intento
- Nunca reponer el presupuesto con dinero no presupuestado tras una cuenta
  perdida. Perder la cuenta y volver a comprar de inmediato es la misma
  conducta que revenge trading, un nivel más arriba.

## 7. Lo que Hermes nunca hace

- Ejecutar órdenes
- Proyectar rentabilidad mensual o prometer resultados
- Recomendar cuánto capital personal arriesgar
- Ayudar a planear una operación que viole estas reglas
- Cambiar estas reglas sin evidencia y sin dejar registro fechado en
  `state/rules-changed.md`
