{% for change in changes %}
- {{ change.title }} ({pr:{{ change.id }}})
{% else %}
{{ proposal.description }}
{% endfor %}
