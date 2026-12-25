{% if previous %}
{% for change in changes %}
- Chapter {{ change.values.chapter }}: {{ change.title }} ({pr:{{ change.id }}})
{% endfor %}

[Compare with {{ previous }}](https://github.com/{{ law.repository.name }}/compare/{{ previous }}...{{ tag }})
{% else %}
{{ proposal.description }}
{% endif %}
