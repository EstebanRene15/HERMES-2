# Verificación de reglas y elección de firma

Pediste que no haya cabida a errores. La forma de lograr eso no es que yo
afirme reglas con confianza: es que las reglas queden en un archivo de
configuración fechado, con el nivel de confianza de cada campo explícito, y con
un protocolo de verificación contra la fuente oficial.

**Estado actual: NINGÚN campo está verificado contra help center oficial.**
Todo en `config/propfirms.json` viene de investigación web, y las fuentes se
contradicen entre sí en varios puntos.

---

## Contradicciones encontradas

Estas son reales y hay que resolverlas antes de pagar:

| Campo | Fuente A | Fuente B | Impacto si se modela mal |
|---|---|---|---|
| Topstep MLL 50K | $2.000 | $2.500 | 25% de diferencia en el colchón |
| Apex consistencia | Sin regla en evaluación | 30% en evaluación | Determina si el sizing es válido |
| Apex consistencia retiro | 50% (actual) | 30% (legacy) | Bloquea o no el primer retiro |
| Topstep consistencia | 50% Combine | 40% XFA | Distinto por etapa |

Una fuente afirma que el modo de trailing de Apex es EOD; otra que es
intradía; la explicación es que Apex vende **ambos productos** y el intradía
cuesta unos $100 menos. Confundirlos cambia por completo el riesgo.

---

## Protocolo de verificación

Antes de comprometer un peso, verificar cada campo directamente en el help
center de la firma y actualizar el JSON. No en reviews, no en blogs de
afiliados — casi todo lo que aparece buscando "mejor prop firm" es contenido de
afiliación con incentivo económico en que te registres.

Para cada firma candidata, confirmar en la fuente oficial:

- [ ] Tamaño de cuenta y objetivo de profit
- [ ] Monto exacto del máximo de pérdida
- [ ] **Modo de trailing**: intradía sobre no realizado / EOD con breach en
      tiempo real / EOD puro. Este es el campo más importante y el que más se
      malinterpreta
- [ ] Punto exacto donde el trailing se congela
- [ ] Límite de pérdida diaria: ¿existe? ¿es opcional? ¿tocarlo es violación o
      solo pausa el día?
- [ ] Regla de consistencia: porcentaje, base de cálculo (¿sobre el objetivo o
      sobre el profit total?), etapa donde aplica (evaluación / fondeado /
      retiro) y **efecto** (reprueba, sube el objetivo, o bloquea el retiro)
- [ ] Días mínimos de trading y días ganadores mínimos con su monto
- [ ] Límite de contratos en evaluación y en cuenta fondeada (suelen diferir)
- [ ] Reglas sobre noticias, automatización, EAs y copy trading
- [ ] Reglas de inactividad que cierran la cuenta
- [ ] Costo total real: mensualidad, activación, resets
- [ ] Mecánica de retiro: frecuencia, mínimo, buffer requerido, método de pago

Cada campo verificado se actualiza en `config/propfirms.json` con su fecha, y
el cambio se registra en `state/rules-changed.md`.

---

## Matriz de decisión

Con lo que sé hoy y tu restricción de menos de US$200:

### Topstep — Trading Combine 50K
**A favor:** la firma de futuros más antigua en operación continua (2012).
Trailing EOD, que es estructuralmente más indulgente que el intradía. La regla
de consistencia no reprueba — solo sube el objetivo. Publica historial mensual
de pagos.

**En contra:** $49/mes más $149 de activación son $198 por un mes. **Consume tu
presupuesto completo y deja cero reserva**, lo que viola tu propia regla de
mantener ~$100 para un reset. Y su MLL se monitorea en tiempo real incluyendo
no realizado, así que el "EOD" es un híbrido, no un EOD puro.

### Apex — 50K Full Eval, trail intradía
**A favor:** con promoción (corren descuentos de 80–85% con frecuencia) es la
opción más barata y deja reserva intacta. Sin límite de pérdida diaria. Cinco
años operando, sobrevivió la sacudida post-MyForexFunds. Permite estrategias
algorítmicas en la mayoría de cuentas, cosa rara en el sector.

**En contra:** el trail intradía sigue el pico de equity **no realizado**. Una
ganancia abierta de $1.500 que se devuelve te cuesta $1.500 de colchón sin
haber cerrado nada. Es el modo más estricto que existe. Además la información
sobre consistencia es la de menor confianza de las tres firmas.

**Matiz relevante para ti:** el trail intradía castiga a quien deja correr
ganadoras. Un scalper que toma profit rápido está estructuralmente menos
expuesto a ese castigo que un swing trader. No es descalificante, pero exige
que el sistema realmente tome profit rápido — y eso lo mide el backtest, no la
intención.

### MyFundedFutures — Rapid EOD 50K
**A favor:** trailing EOD durante evaluación y fondeo, el modo más indulgente.
Sin fee de activación. Sin límite de pérdida diaria. Elegibilidad de retiro
rápida.

**En contra:** producto lanzado en agosto de 2026 — prácticamente sin historial.
La consistencia del 30% sobre profit total es la más estricta de las tres: con
objetivo de $3.000, tu mejor día no puede superar $900. Un día de $1.200 te
obliga a llegar a $4.000 de profit total para poder pasar.

---

## Lo que dicen los datos, no mi preferencia

El orden que sale de tu restricción presupuestaria y de la estructura de reglas:

1. **MyFundedFutures Rapid EOD** si la verificación confirma el trailing EOD y
   el costo sin activación. Mejor estructura de reglas por el precio.
2. **Apex intradía en promoción** si el backtest confirma que tu sistema toma
   profit rápido y no deja ganancias abiertas expuestas.
3. **Topstep** queda fuera por presupuesto, no por calidad. Si el presupuesto
   subiera, es la que tiene el mejor historial.

Pero esta decisión **no se toma ahora**. Se toma en Fase 4, con dos insumos que
todavía no existen: las reglas verificadas contra la fuente, y la distribución
real de tu P&L diario corriendo por `prop_sim.py` con cada juego de reglas. La
firma correcta depende de la forma de tu curva, no de una tabla comparativa.

La regla del 30% de consistencia, por ejemplo, es irrelevante para un scalper
con días parejos y letal para uno que hace su mes en dos sesiones. Cuál eres tú
lo dice tu backtest.
