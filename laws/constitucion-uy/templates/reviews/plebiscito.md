{% set total = votantes or votos_si + votos_no %}
**Cuerpo Electoral: {{ "aprobada" if proposal.state == "merged" else "rechazada" }}** ({{ fecha }})

| | Cantidad | Porcentaje |
|---|---:|---:|
{% if habilitados %}
| Habilitados | {{ habilitados | number }} | |
{% endif %}
{% if votantes %}
| Votantes | {{ votantes | number }} | {{ votantes | percent(habilitados) }} % |
{% endif %}
{% for nombre, votos in [("Sí", votos_si), ("No", votos_no), ("En blanco", en_blanco), ("Anulados", anulados), ("Observados", observados)] if votos %}
| {{ nombre }} | {{ votos | number }} | {{ votos | percent(total) }} % |
{% endfor %}
{% if solo_papeleta_si %}

Solo había papeleta por sí. No ponerla contaba como voto en contra.
{% endif %}
{% if notas %}

{{ notas | trim }}
{% endif %}
{% if fuente %}

Fuente: [{{ fuente.nombre }}]({{ fuente.url }})
{% endif %}
