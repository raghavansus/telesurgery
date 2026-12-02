"""Eight study conditions: four detector presentations per canonical anatomy."""
from typing import NamedTuple


class StudyTrack(NamedTuple):
    phantom: int
    mirror_x: bool
    mirror_y: bool


STUDY_TRACKS = {
    f'{family}-{letter}': StudyTrack(phantom, flip_x, flip_y)
    for family, phantom in (('distal', 8), ('fork', 9))
    for letter, (flip_x, flip_y) in zip('abcd', ((False, False), (True, False),
                                                 (False, True), (True, True)))
}


def get_study_track(name):
    try:
        return STUDY_TRACKS[name]
    except KeyError:
        raise ValueError(f'Unknown study track {name!r}; choose from {", ".join(STUDY_TRACKS)}') from None
