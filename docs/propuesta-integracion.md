# AgroAid + NDVI satelital: propuesta de integración

**AgroAid** es un asistente de IA para decisiones agrícolas que ahora lee el estado satelital del lote del productor y lo usa para responder con contexto.

## 1. Problema

Los datos del campo existen (imágenes satelitales, maquinaria, monitoreo), pero el productor no los interpreta a tiempo. Ve un mapa de colores, no sabe qué significa para su lote y consulta sin ese dato en la mano. El asistente de IA, a su vez, responde a ciegas: no sabe qué cultivo tiene ni cómo viene el lote.

## 2. Solución

NDVI de Sentinel-2 más un asistente de IA con contexto del lote.

1. El productor dibuja o importa el polígono de su lote (GeoJSON o KML) y indica cultivo y etapa.
2. AgroAid calcula el NDVI medio con imágenes Sentinel-2 L2A, solo con píxeles sin nubes, y guarda la serie: valor, tendencia contra 15 días, nubosidad y antigüedad de la imagen.
3. Al consultar, el asistente recibe un bloque de texto con ese estado, interpretado según la etapa (un NDVI bajo en siembra es normal, en pleno desarrollo puede ser estrés):

```
[ESTADO DEL LOTE]
Lote: La Cañada (45 ha) | Cultivo: Soja | Etapa: V6
NDVI actual: 0.62 (01/10), +0.05 vs 15 días → vigor normal, en aumento
Calidad del dato: 8% nubes, imagen de hace 4 días
```

4. Si el NDVI contradice lo que cuenta el productor, el asistente lo señala. Si el dato tiene más de 10 días o hay muchas nubes, avisa que puede estar desactualizado y baja la confianza de la respuesta.

**Límites que decimos de frente:** el NDVI mide vigor, no la causa. Un valor bajo no implica plaga, y el asistente no diagnostica a partir de él. La resolución es de 10 m y llega una imagen nueva cada ~5 días, menos si hay nubes.

## 3. Qué aporta a cada plataforma

| Plataforma | Qué tiene | Qué aporta AgroAid |
|---|---|---|
| **Auravant** | Lotes y mapas de NDVI | Una capa conversacional encima: el productor pregunta en lenguaje natural y recibe un diagnóstico que cita el dato del lote. |
| **FieldView (Climate)** | Datos de maquinaria y de rendimiento | El NDVI satelital junto al historial de campo permite recomendaciones más precisas. Está más orientado a Estados Unidos, así que conviene apuntar a su API de desarrolladores. |
| **DJI (Terra / Agras)** | Dron de alta resolución | El satélite monitorea todo el campo con poco costo y frecuencia. Si el NDVI cae en una zona, el asistente sugiere volar el dron ahí. |

**A confirmar con cada plataforma antes de prometer nada:** alcance de la API, requisitos y costos de acceso, términos de uso de los datos y si hay programa de partners. Verificamos que existen portales de desarrolladores de FieldView (`dev.fieldview.com`), Auravant (`developer.auravant.com`) y DJI (`developer.dji.com`), pero no revisamos su documentación en detalle. En DJI, el portal público lista SDKs para drones; hay que confirmar si hay una vía equivalente para Agras o Terra.

## 4. Demo

Lo que muestra el video (2 minutos):

1. **(0:00)** Lotes: se importa un GeoJSON o se dibuja el polígono, con cultivo y etapa.
2. **(0:25)** La tarjeta NDVI: valor, semáforo, tendencia, nubosidad y gráfico de la serie. Se muestra también el estado "sin imagen limpia reciente".
3. **(0:55)** En el chat, se elige el lote y se pregunta, por ejemplo, "veo manchas amarillas en mi soja, ¿qué hago?". La respuesta cita el NDVI y su fecha, y aclara que el NDVI no identifica la causa.
4. **(1:30)** Se repite sin lote para comparar, y con un dato viejo para mostrar el aviso de "desactualizado" y la menor confianza.
5. **(1:50)** Cierre con lo que pedimos.

## 5. Qué pedimos

- **Acceso a la API** de desarrolladores de cada plataforma, para integrar lotes y capas en lugar de cargarlos a mano.
- **Un piloto** acotado con un grupo pequeño de productores y lotes reales.
- **Un acuerdo de referidos** o de listado en su marketplace de aplicaciones, si existe.

## Notas técnicas

- Fuente de imágenes: Sentinel-2 L2A vía Microsoft Planetary Computer (STAC). Es abierta, pero el servicio no tiene SLA: para producción hay que evaluar una fuente con garantías, como Copernicus Data Space o un proveedor comercial.
- El dato satelital no reemplaza el criterio de un agrónomo. AgroAid sigue absteniéndose cuando la información es insuficiente.
