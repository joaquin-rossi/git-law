{% set filas = [("Firmantes", firmantes), ("Exigidos", exigidos), ("Total de legisladores", miembros)] | selectattr(1) | list %}
**{{ by }}: proyecto presentado** ({{ date }})
{% if filas %}

| | Cantidad |
|---|---:|
{% for nombre, cantidad in filas %}
| {{ nombre }} | {{ cantidad | number }} |
{% endfor %}
{% endif %}
{% if notas %}

{{ notas | trim }}
{% endif %}
{% if fuente %}

Fuente: [{{ fuente.nombre }}]({{ fuente.url }})
{% endif %}
