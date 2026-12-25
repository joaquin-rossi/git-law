{% if votes_for is not none %}
{% set outcome = result or ("passed" if 3 * votes_for >= 2 * (votes_for + votes_against) else "rejected") %}
{% else %}
{% set outcome = result %}
{% endif %}
**{{ by }}: {{ outcome }}** ({{ date }})
{% if votes_for is not none %}

| | Votes | Share |
|---|---:|---:|
| Yeas | {{ votes_for | number }} | {{ votes_for | percent(votes_for + votes_against) }}% |
| Nays | {{ votes_against | number }} | {{ votes_against | percent(votes_for + votes_against) }}% |

It needed two thirds.
{% endif %}
{% if notes %}

{{ notes | trim }}
{% endif %}
{% if source %}

Source: [{{ source.name }}]({{ source.url }})
{% endif %}
