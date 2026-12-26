{% for change in changes %}
- {{ change.title }}
{% endfor %}
Since {{ previous or "the start" }}.
