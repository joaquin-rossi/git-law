{% if previous %}
## Reformas

{% for change in changes %}
- {{ change.title }} ({pr:{{ change.id }}})
{% endfor %}

[Comparar con {{ previous }}](https://github.com/{{ law.repository.name }}/compare/{{ previous }}...{{ tag }})
{% else %}
{{ proposal.description }}
{% endif %}
