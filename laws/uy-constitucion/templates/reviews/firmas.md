{% set filas = [("Entregadas", entregadas), ("Exigidas", exigidas), ("Válidas", validas), ("Anuladas", anuladas)] | selectattr(1) | list %}
**{{ by }}: firmas presentadas** ({{ date }})
{% if filas %}

| | Cantidad |
|---|---:|
{% for nombre, cantidad in filas %}
| {{ nombre }} | {{ cantidad | number }} |
{% endfor %}
{% endif %}
{% if verificadas %}

La Corte Electoral terminó de verificarlas el {{ verificadas }}.
{% endif %}
{% if notas %}

{{ notas | trim }}
{% endif %}
{% if fuente %}

Fuente: [{{ fuente.nombre }}]({{ fuente.url }})
{% endif %}
