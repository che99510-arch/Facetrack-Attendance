"""
Biometric consent policy registry — Phase C7-A.

The policy text a student (or institutional representative) agrees to is
versioned: every version is immutable once published, and each consent record
stores the exact version the person saw. Changing the policy means publishing
a new version (bump ``CURRENT_VERSION`` and add the entry below); consents
recorded against an older version remain valid evidence of what was agreed
at the time, and the student is asked to re-consent to the current wording.

Keep the list append-only. Never edit a published version's text.
"""

# Published consent policy versions, newest last.
POLICY_VERSIONS = [
    {
        'version': '1.0',
        'effective_date': '2026-01-01',
        'summary': 'Initial biometric consent policy for attendance recognition.',
        'text': (
            'FaceTrack stores an encrypted mathematical representation (face '
            'template) of your face photograph, not the photograph itself, to '
            'recognise you at attendance sessions. Your template is used only '
            'for attendance, is encrypted at rest, and is never shared with '
            'other institutions. You can withdraw consent at any time; '
            'withdrawal deletes your face template.'
        ),
    },
    {
        'version': '2.0',
        'effective_date': '2026-12-01',
        'summary': 'Adds retention, deletion receipts, and data-export rights.',
        'text': (
            'FaceTrack stores an encrypted mathematical representation (face '
            'template) of your face photograph, not the photograph itself, to '
            'recognise you at attendance sessions. Your template is used only '
            'for attendance, is encrypted at rest, and is never shared with '
            'other institutions. Enrollment photos are deleted after the '
            'template is generated; unknown-face snapshots are deleted per '
            'the institution retention policy. You can withdraw consent at '
            'any time: withdrawal deletes your face template and produces a '
            'signed deletion receipt. You can export a copy of your personal '
            'data from your student portal.'
        ),
    },
]

# The version currently presented to users. Bump when a new entry is added.
CURRENT_VERSION = '2.0'


def get_policy(version: str | None = None) -> dict | None:
    """Return the policy dict for ``version`` (or the current one)."""
    target = version or CURRENT_VERSION
    for entry in POLICY_VERSIONS:
        if entry['version'] == target:
            return entry
    return None


def current_policy() -> dict:
    return get_policy(CURRENT_VERSION)


def is_current(version: str | None) -> bool:
    return version == CURRENT_VERSION
