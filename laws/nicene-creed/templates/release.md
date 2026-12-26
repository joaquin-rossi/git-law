Adopted: {{ proposal.decided }}.
{% if previous %}

## Changes

{% for change in changes %}
- {{ change.title }} ({pr:{{ change.id }}})
{% endfor %}

[Compare with {{ previous }}](https://github.com/{{ law.repository.name }}/compare/{{ previous }}...{{ tag }})
{% else %}

{{ proposal.description }}
{% endif %}
