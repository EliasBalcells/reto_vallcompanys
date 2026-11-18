# Reglas del reto: agente PedidoPienso

Implementar un agente que prepare, valide y cree pedidos de pienso desde el reloj.

Este documento recoge los requisitos del reto. Las explicaciones, los ejemplos, los formatos y los endpoints están en [GUIA_PEDIDO_PIENSO.md](GUIA_PEDIDO_PIENSO.md).

## Reglas obligatorias

### 1. Una sola granja por pedido

Cada pedido debe pertenecer a una única granja.

### 2. Varios piensos y silos

Debe ser posible incluir varios piensos en un pedido y repartir un mismo pienso entre varios silos de esa granja.

### 3. Granja existente y vigente

La granja debe existir y estar vigente. Si no cumple ambas condiciones, se debe rechazar el pedido.

### 4. Lote activo

El pedido debe usar un lote activo de la granja. Si no hay ninguno, se debe rechazar. Si hay varios, se debe pedir al usuario que escoja uno.

### 5. Silos y capacidades

Cada silo debe existir, pertenecer a la granja y admitir la cantidad solicitada sin superar su capacidad. Si varias líneas usan el mismo silo, se debe comprobar la cantidad total destinada a él.

### 6. Programa según el tipo de granja

Se debe aplicar el programa correspondiente al circuito de la granja:

- `MADRES`: el pienso debe estar permitido en el silo indicado por el programa.
- `ENGORDE`: se debe validar la etapa, el pienso permitido y los mínimos y máximos para pasar de etapa. En la última etapa no se permite pienso medicado.

Se deben rechazar los piensos incompatibles con el circuito o la etapa, o que superen el máximo permitido. Para pasar a la siguiente etapa, debe haberse alcanzado el mínimo de la anterior.

Los kilos incluidos en el pedido deben tenerse en cuenta junto con el consumo real para validar mínimos y máximos.

El cálculo de la etapa actual y los umbrales está explicado en [Circuitos de alimentación y validación](GUIA_PEDIDO_PIENSO.md#circuitos-de-alimentación-y-validación).

### 7. Matching de granja, pienso y silo

Se deben identificar los valores oficiales a partir del texto recibido por voz. Si hay varios candidatos o ninguna coincidencia fiable, se debe pedir aclaración. Los endpoints y la creación del pedido deben recibir los códigos oficiales.

La explicación y los ejemplos están en [Resolución obligatoria de granja, pienso y silo](GUIA_PEDIDO_PIENSO.md#resolución-obligatoria-de-granja-pienso-y-silo).

### 8. Entre 5000 y 27000 kg por pedido

El total de cada pedido debe estar entre `5000` y `27000` kg, ambos incluidos. Cada línea debe tener una cantidad positiva.

Si no se cumple, se debe rechazar y pedir corrección. La división en varios pedidos es opcional (ver regla opcional).

### 9. Confirmación antes de crear

Solo se puede crear un pedido completo y validado después de que el usuario confirme el resumen.

### 10. Poder salir del agente

El usuario debe poder salir en cualquier momento. Al salir, se debe llamar a `self.end_conversation()`.

El funcionamiento del cierre está explicado en [Cierre de conversación](GUIA_PEDIDO_PIENSO.md#cierre-de-conversación).

## Reglas opcionales

### 1. Consultas informativas

Permitir consultar granjas, piensos, silos y programas.

### 2. División automática de pedidos grandes

Dividir solicitudes superiores a `27000` kg en varios pedidos. Cada pedido generado debe cumplir todas las reglas obligatorias, incluidos el mínimo y el máximo de kilos.

### 3. Mensajes más naturales

Ofrecer mensajes claros, cortos y adecuados para la pantalla del reloj.

### 4. Piensos secundarios por etapa

Permitir piensos secundarios de `ENGORDE` únicamente en la etapa que les corresponde, validando la cantidad contra el pendiente de esa etapa (`Prevista - Real`). No se pueden usar en granjas de `MADRES`.

### 5. Mensaje informativo de la granja

Mostrar, después de validar la granja, su etapa actual, el pienso principal y la cantidad pendiente (`Prevista - Real`).

### 6. Cálculo de la fecha de entrega

Calcular automáticamente `FechaPedido` como fecha de entrega solicitada, usando la hora actual de España y una hora de corte de las `13:00`.

- Antes de las `13:00`: entrega base al día siguiente.
- A partir de las `13:00`: entrega base al segundo día siguiente.
- Si cae en fin de semana, moverla al siguiente día laborable.
- Excepción del viernes: antes de las `13:00`, entrega el lunes; a partir de las `13:00`, entrega el martes.

Si el usuario indica una fecha concreta:

- Respetarla si cae entre lunes y viernes y tiene un formato válido.
- Si cae en sábado o domingo, ajustarla al lunes si el pedido se realiza antes de las `13:00`, o al martes si se realiza a partir de esa hora.
- Para expresiones como `día 25`, usar el mes y año actuales; si la fecha ya ha pasado, usar la siguiente ocurrencia válida.

Enviar la fecha en formato `YYYYMMDD`.

Esta mejora es opcional. El funcionamiento básico puede usar la fecha actual o la indicada por el usuario.

## Ante un rechazo

Explicar brevemente el motivo y pedir el dato que debe corregirse. Un error de validación no debe cerrar el agente ni crear el pedido.
