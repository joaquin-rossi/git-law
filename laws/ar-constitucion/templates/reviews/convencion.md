**{{ by }}: {{ "rechazada" if rechazada else "aprobada" }}** ({{ date }})
{% if votos_si %}

{{ votos_si }} votos a favor y {{ votos_no }} en contra.
{% endif %}
{% if miembros %}

La integraban {{ miembros }} convencionales.
{% endif %}
{% if notas %}

{{ notas | trim }}
{% endif %}
{% if fuente %}

Fuente: [{{ fuente.nombre }}]({{ fuente.url }})
{% endif %}
