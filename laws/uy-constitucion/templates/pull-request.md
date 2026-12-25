{{ proposal.description }}
{% if proposal.reverts or proposal.partially_reverts %}

## Reversión

{% for id in proposal.reverts %}
- Revierte {pr:{{ id }}}
{% endfor %}
{% for id in proposal.partially_reverts %}
- Revierte en parte {pr:{{ id }}}
{% endfor %}
{% endif %}
