**{{ by }}: adopted** ({{ date }})

Resolution {{ resolution }}.
{% if votes_for %}

{{ votes_for }} votes in favour, {{ votes_against }} against and {{ abstentions }} abstentions.
{% endif %}
{% if notes %}

{{ notes | trim }}
{% endif %}
