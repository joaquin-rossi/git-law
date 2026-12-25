{% if previous %}
In force since {{ proposal.in_force }}.

## Reforms

{% for change in changes %}
- {{ change.title }} ({pr:{{ change.id }}})
{% endfor %}

[Compare with {{ previous }}](https://github.com/{{ law.repository.name }}/compare/{{ previous }}...{{ tag }})
{% else %}
In force since {{ proposal.in_force }}.

{{ proposal.description }}
{% endif %}
