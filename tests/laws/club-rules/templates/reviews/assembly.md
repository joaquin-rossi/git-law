The assembly {{ "rejected" if proposal.state == "closed" else "passed" }} it with {{ votes_for | percent(votes_for + votes_against) }}% of the votes. The club had {{ members | number }} members.
