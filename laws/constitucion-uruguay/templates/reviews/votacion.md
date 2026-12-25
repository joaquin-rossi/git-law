**{{ by }}: aprobada** ({{ date }})
{% if votos_si %}

{{ votos_si }} votos a favor{% if votos_no %} y {{ votos_no }} en contra{% endif %}{% if miembros %}, en un total de {{ miembros }}{% endif %}.
{% endif %}
{% if notas %}

{{ notas | trim }}
{% endif %}
{% if fuente %}

Fuente: [{{ fuente.nombre }}]({{ fuente.url }})
{% endif %}
