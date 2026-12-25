**{{ by }}: {{ result or "ratified" }}** ({{ date }})
{% if ratified %}

{{ ratified }} of the {{ states }} States{% if by_conventions %}, by conventions{% endif %}. It needed three fourths.
{% elif states %}

It needed three fourths of the {{ states }} States.
{% endif %}
{% if notes %}

{{ notes | trim }}
{% endif %}
{% if source %}

Source: [{{ source.name }}]({{ source.url }})
{% endif %}
