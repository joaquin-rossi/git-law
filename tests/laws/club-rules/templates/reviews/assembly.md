The assembly {{ "passed" if proposal.state == "merged" else "rejected" }} it with {{ votes_for | percent(votes_for + votes_against) }}% of the votes. The club had {{ members | number }} members.
