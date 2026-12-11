"""Reviewed fast-path claim templates."""

from __future__ import annotations

from collections.abc import Callable


def _rendering(lang: str, text: str, *, reviewed: bool) -> dict:
    return {
        "lang": lang,
        "text": text,
        "origin": "authored" if lang == "en" else "translated",
        "human_reviewed": reviewed,
    }


def render(
    kind: str,
    lang: str,
    values: dict[str, str | int | float],
    *,
    reviewed: bool = True,
) -> str:
    template = TEMPLATES[kind][lang]
    return template.format(**values)


def renderings(kind: str, values: dict[str, str | int | float]) -> list[dict]:
    return [
        _rendering("en", render(kind, "en", values), reviewed=False),
        _rendering("fr", render(kind, "fr", values), reviewed=True),
        _rendering("sw", render(kind, "sw", values), reviewed=True),
    ]


def template_text(kind: str, lang: str, values: dict[str, str | int | float]) -> str | None:
    try:
        return render(kind, lang, values)
    except KeyError:
        return None


TEMPLATES: dict[str, dict[str, str]] = {
    "goal": {
        "en": "{player} scores for {team}; the shot carried {xg} xG.",
        "fr": "{player} marque pour {team} ; la frappe valait {xg} xG.",
        "sw": "{player} afunga kwa {team}; shuti hiyo ilikuwa na xG ya {xg}.",
    },
    "lead_change": {
        "en": "{leader} now lead {trailer} {leader_goals}-{trailer_goals}.",
        "fr": "{leader} mène désormais {trailer} {leader_goals}-{trailer_goals}.",
        "sw": "{leader} sasa wanaongoza {trailer} {leader_goals}-{trailer_goals}.",
    },
    "high_xg": {
        "en": "{team} created a high-quality chance worth {xg} xG.",
        "fr": "{team} s'est créé une occasion de grande qualité à {xg} xG.",
        "sw": "{team} alitengeneza nafasi nzuri yenye thamani ya xG {xg}.",
    },
    "threshold_speed": {
        "en": "{player} reached {observed} km/h.",
        "fr": "{player} a atteint {observed} km/h.",
        "sw": "{player} alifikia kilomita {observed} kwa saa.",
    },
    "threshold_distance": {
        "en": "{player} covered {observed} km.",
        "fr": "{player} a parcouru {observed} km.",
        "sw": "{player} alikimbia kilomita {observed}.",
    },
    "period_score": {
        "en": "At this break, {leader} lead {trailer} {leader_goals}-{trailer_goals}.",
        "fr": "À la pause, {leader} mène {leader_goals}-{trailer_goals} contre {trailer}.",
        "sw": (
            "Wakati wa mapumziko, {leader} wanaongoza {leader_goals}-{trailer_goals} "
            "dhidi ya {trailer}."
        ),
    },
    "period_level": {
        "en": "At this break, the score is {home_goals}-{away_goals}.",
        "fr": "À la pause, le score est de {home_goals}-{away_goals}.",
        "sw": "Wakati wa mapumziko, matokeo ni {home_goals}-{away_goals}.",
    },
}


RENDERERS: dict[str, Callable[[dict[str, str | int | float]], list[dict]]] = {
    kind: (lambda values, key=kind: renderings(key, values)) for kind in TEMPLATES
}

