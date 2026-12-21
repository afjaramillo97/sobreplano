"""Actions of a dry run (SPEC 15c): they say what would happen and touch nothing."""

from sobreplano.domain.watch import Candidate, WageFinding


class DryRunActions:
    """WatchActions that open nothing; known_keys is empty unless given."""

    def __init__(self, known: set[str] | None = None) -> None:
        self._known = known or set()

    def known_keys(self) -> set[str]:
        """The keys given at construction."""
        return set(self._known)

    def open_issue(self, candidate: Candidate) -> str:
        """Nothing: returns what would have been done."""
        return f"dry run: issue for {candidate.key}"

    def source_down(self, source: str, reason: str) -> str:
        """Nothing: returns what would have been done."""
        return f"dry run: source down {source}"

    def propose_wage(self, finding: WageFinding) -> str:
        """Nothing: returns what would have been done."""
        return f"dry run: PR for the {finding.year} minimum wage ({finding.decree})"
